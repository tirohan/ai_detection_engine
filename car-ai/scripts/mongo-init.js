// MongoDB initialization script for Car AI Detection Service

print('🚀 Initializing Car AI MongoDB database...');

// Switch to car_ai_dev database
db = db.getSiblingDB('car_ai_dev');

// Create collections with validation
print('📋 Creating collections...');

// Inspections collection
db.createCollection('inspections', {
    validator: {
        $jsonSchema: {
            bsonType: 'object',
            required: ['inspection_id', 'vin', 'user_id', 'status'],
            properties: {
                inspection_id: {
                    bsonType: 'string',
                    description: 'Unique inspection identifier'
                },
                vin: {
                    bsonType: 'string',
                    pattern: '^[A-HJ-NPR-Z0-9]{17}$',
                    description: 'Valid 17-character VIN'
                },
                user_id: {
                    bsonType: 'string',
                    description: 'User identifier'
                },
                status: {
                    bsonType: 'string',
                    enum: ['pending', 'processing', 'completed', 'failed'],
                    description: 'Inspection status'
                },
                storage_mode: {
                    bsonType: 'string',
                    enum: ['online', 'offline'],
                    description: 'Storage mode used'
                },
                created_at: {
                    bsonType: 'date',
                    description: 'Creation timestamp'
                }
            }
        }
    }
});

// Create indexes
print('🔍 Creating indexes...');

// Primary lookup indexes
db.inspections.createIndex({ 'inspection_id': 1 }, { unique: true });
db.inspections.createIndex({ 'user_id': 1, 'created_at': -1 });
db.inspections.createIndex({ 'vin': 1, 'created_at': -1 });
db.inspections.createIndex({ 'request_hash': 1 });

// Query performance indexes
db.inspections.createIndex({ 'status': 1 });
db.inspections.createIndex({ 'storage_mode': 1 });
db.inspections.createIndex({ 'user_id': 1, 'vin': 1, 'created_at': -1 });

// GridFS indexes (for fs.files and fs.chunks)
db.fs.files.createIndex({ 'filename': 1 });
db.fs.files.createIndex({ 'metadata.inspection_id': 1 });
db.fs.files.createIndex({ 'metadata.view_tag': 1 });
db.fs.files.createIndex({ 'metadata.image_type': 1 });
db.fs.chunks.createIndex({ 'files_id': 1, 'n': 1 }, { unique: true });

print('✅ MongoDB initialization completed successfully!');
print('📊 Database: car_ai_dev');
print('🗂️  Collections: inspections, fs.files, fs.chunks');
print('🔍 Indexes created for optimal query performance');

// Optional: Create sample data for development
if (false) { // Set to true if you want sample data
    print('📝 Creating sample data...');
    
    const sampleInspection = {
        inspection_id: 'sample-' + new Date().getTime(),
        vin: '1HGBH41JXMN109186',
        user_id: 'dev_user',
        request_hash: 'sample_hash_' + Math.random().toString(36).substr(2, 9),
        model_version: {
            name: 'gemini-2.5-flash',
            version: 'dev'
        },
        views: [],
        summary: {
            total_defects: 0,
            severity: 'minor',
            estimated_cost: 0,
            confidence: 1.0
        },
        processing: {
            total_duration_ms: 1000,
            phase1_duration_ms: 500,
            phase2_duration_ms: 500,
            gemini_calls: 2
        },
        storage_mode: 'online',
        status: 'completed',
        created_at: new Date()
    };
    
    db.inspections.insertOne(sampleInspection);
    print('✅ Sample inspection created with ID: ' + sampleInspection.inspection_id);
}

print('🎉 Car AI MongoDB setup complete!');;