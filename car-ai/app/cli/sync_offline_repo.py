#!/usr/bin/env python3
"""
Offline Repository Sync CLI

Syncs offline inspection data to MongoDB when available.
Converts file-based storage to GridFS and updates manifests.
"""

import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List

import typer
from rich.console import Console
from rich.progress import track, Progress, SpinnerColumn, TextColumn
from rich.table import Table
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

from ..config import settings
from ..models.mongo import MongoConnection
from ..utils.offline_repo import offline_repo
from ..telemetry import update_offline_pending

# Setup
console = Console()
logger = logging.getLogger(__name__)

app = typer.Typer(help="Sync offline repository to MongoDB")


async def connect_to_mongo():
    """Connect to MongoDB"""
    if not settings.mongo_uri:
        console.print("❌ [red]MONGO_URI not configured[/red]")
        raise typer.Exit(1)
    
    try:
        await MongoConnection.connect(settings.mongo_uri, settings.mongo_db)
        console.print("✅ [green]Connected to MongoDB[/green]")
        return True
    except Exception as e:
        console.print(f"❌ [red]Failed to connect to MongoDB: {e}[/red]")
        return False


async def sync_single_inspection(inspection_dir: Path, dry_run: bool = False) -> Dict[str, Any]:
    """Sync a single inspection directory to MongoDB"""
    
    # Load manifest
    manifest = await offline_repo.get_manifest(inspection_dir)
    if not manifest:
        return {"status": "error", "error": "No manifest found"}
    
    if manifest.get("synced_to_mongo", False):
        return {"status": "already_synced"}
    
    if dry_run:
        return {"status": "would_sync", "inspection_id": manifest["inspection_id"]}
    
    try:
        # Setup GridFS
        gridfs_bucket = AsyncIOMotorGridFSBucket(MongoConnection.db)
        
        # Process each view
        updated_views = []
        for view in manifest["views"]:
            view_tag = view["view_tag"]
            
            # Upload original image to GridFS
            original_path = inspection_dir / view["original_path"]
            if original_path.exists():
                async with await asyncio.open_file(original_path, 'rb') as f:
                    original_bytes = await f.read()
                
                original_gridfs_id = await gridfs_bucket.upload_from_stream(
                    f"{view_tag}_original.jpg",
                    original_bytes,
                    metadata={
                        "content_type": "image/jpeg",
                        "image_type": "original", 
                        "view_tag": view_tag,
                        "inspection_id": manifest["inspection_id"],
                        **view.get("hashes", {})
                    }
                )
                
                # Upload annotated image to GridFS
                annotated_path = inspection_dir / view["annotated_path"]
                if annotated_path.exists():
                    async with await asyncio.open_file(annotated_path, 'rb') as f:
                        annotated_bytes = await f.read()
                    
                    annotated_gridfs_id = await gridfs_bucket.upload_from_stream(
                        f"{view_tag}_annotated.jpg",
                        annotated_bytes,
                        metadata={
                            "content_type": "image/jpeg",
                            "image_type": "annotated",
                            "view_tag": view_tag,
                            "inspection_id": manifest["inspection_id"]
                        }
                    )
                else:
                    annotated_gridfs_id = None
                
                # Update view data
                updated_view = view.copy()
                updated_view["original_gridfs_id"] = str(original_gridfs_id)
                if annotated_gridfs_id:
                    updated_view["annotated_gridfs_id"] = str(annotated_gridfs_id)
                
                # Remove file paths
                updated_view.pop("original_path", None)
                updated_view.pop("annotated_path", None)
                
                updated_views.append(updated_view)
        
        # Store inspection in MongoDB
        from ..models.mongo import store_inspection
        success = await store_inspection(
            inspection_id=manifest["inspection_id"],
            vin=manifest["vin"],
            user_id=manifest["user_id"],
            request_hash=manifest["request_hash"],
            model_version=manifest["model_version"],
            views=updated_views,
            summary=manifest["summary"],
            processing=manifest["processing"],
            storage_mode="online"  # Now online
        )
        
        if success:
            # Update manifest
            await offline_repo.update_manifest(inspection_dir, {
                "synced_to_mongo": True,
                "synced_at": datetime.utcnow().isoformat(),
                "storage_mode": "online",
                "views": updated_views
            })
            
            return {
                "status": "synced", 
                "inspection_id": manifest["inspection_id"],
                "views_count": len(updated_views)
            }
        else:
            return {"status": "error", "error": "Failed to store in MongoDB"}
            
    except Exception as e:
        logger.error(f"Sync failed for {inspection_dir}: {e}")
        return {"status": "error", "error": str(e)}


@app.command()
def sync(
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would be synced without doing it"),
    verbose: bool = typer.Option(False, "-v", "--verbose", help="Verbose output"),
    max_concurrent: int = typer.Option(5, "--max-concurrent", help="Maximum concurrent syncs")
):
    """
    Sync offline repository to MongoDB.
    
    Finds all unsynced inspections and uploads them to MongoDB + GridFS.
    """
    
    if verbose:
        logging.basicConfig(level=logging.INFO)
    
    asyncio.run(sync_main(dry_run, verbose, max_concurrent))


async def sync_main(dry_run: bool, verbose: bool, max_concurrent: int):
    """Main sync logic"""
    
    console.print("🔄 [blue]Car AI Offline Repository Sync[/blue]")
    console.print()
    
    # Connect to MongoDB
    if not await connect_to_mongo():
        raise typer.Exit(1)
    
    # Get unsynced inspections
    unsynced_dirs = offline_repo.list_unsynced_inspections()
    
    if not unsynced_dirs:
        console.print("✅ [green]No inspections to sync[/green]")
        return
    
    console.print(f"📋 Found {len(unsynced_dirs)} inspections to sync")
    
    if dry_run:
        console.print("🔍 [yellow]DRY RUN - no changes will be made[/yellow]")
    
    console.print()
    
    # Sync inspections
    results = {
        "synced": 0,
        "already_synced": 0,
        "errors": 0,
        "would_sync": 0
    }
    
    # Create semaphore for concurrent control
    semaphore = asyncio.Semaphore(max_concurrent)
    
    async def sync_with_semaphore(inspection_dir):
        async with semaphore:
            return await sync_single_inspection(inspection_dir, dry_run)
    
    # Progress tracking
    if verbose:
        for inspection_dir in track(unsynced_dirs, description="Syncing..."):
            result = await sync_with_semaphore(inspection_dir)
            
            status = result["status"]
            results[status] = results.get(status, 0) + 1
            
            if verbose:
                if status == "synced":
                    console.print(f"✅ Synced: {result['inspection_id']}")
                elif status == "error":
                    console.print(f"❌ Error: {result['inspection_id']} - {result['error']}")
    else:
        # Batch process with progress bar
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            task = progress.add_task("Syncing inspections...", total=len(unsynced_dirs))
            
            tasks = [sync_with_semaphore(inspection_dir) for inspection_dir in unsynced_dirs]
            for result in await asyncio.gather(*tasks):
                status = result["status"]
                results[status] = results.get(status, 0) + 1
                progress.advance(task)
    
    # Results summary
    console.print()
    table = Table(title="Sync Results")
    table.add_column("Status", style="cyan")
    table.add_column("Count", justify="right", style="green")
    
    for status, count in results.items():
        if count > 0:
            table.add_row(status.replace("_", " ").title(), str(count))
    
    console.print(table)
    
    # Update metrics
    remaining = results.get("errors", 0) + len(offline_repo.list_unsynced_inspections())
    update_offline_pending(remaining)
    
    if results.get("errors", 0) > 0:
        console.print(f"⚠️  [yellow]{results['errors']} inspections failed to sync[/yellow]")
        raise typer.Exit(1)
    
    console.print("🎉 [green]Sync completed successfully![/green]")
    await MongoConnection.disconnect()


@app.command()
def status():
    """Show offline repository status"""
    
    console.print("📊 [blue]Offline Repository Status[/blue]")
    console.print()
    
    stats = offline_repo.get_repository_stats()
    
    table = Table()
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right", style="green")
    
    table.add_row("Repository Path", stats["repo_path"])
    table.add_row("Total Inspections", str(stats["total_inspections"]))
    table.add_row("Unsynced Inspections", str(stats["unsynced_inspections"]))
    table.add_row("Total Size", f"{stats['total_size_bytes'] / 1024 / 1024:.1f} MB")
    
    if "error" in stats:
        table.add_row("Error", stats["error"], style="red")
    
    console.print(table)


if __name__ == "__main__":
    app()