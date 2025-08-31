# 🚀 Deployment Guide

This guide covers deployment options for the Car AI Damage Detection Service.

## 📋 Prerequisites

### System Requirements
- **CPU**: 4+ cores recommended
- **Memory**: 8GB+ RAM (4GB minimum)
- **Storage**: 100GB+ for images and data
- **Network**: Stable internet connection for Gemini API

### Required Services
- Docker & Docker Compose
- Google AI API key (Gemini 2.5 Flash)
- Domain name (for production HTTPS)

## 🏃 Quick Development Setup

### 1. Local Development

```bash
# Clone and setup
git clone <repository-url>
cd car-ai
cp .env.example .env

# Edit .env with your configuration
nano .env

# Start development stack
docker-compose up -d
```

Services will be available at:
- API: http://localhost:8000
- MongoDB: localhost:27017
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000

## 🏭 Production Deployment

### 1. Production Environment Setup

```bash
# Create production directories
sudo mkdir -p /opt/car-ai/data/{mongo,redis,offline_repo,prometheus,grafana}
sudo mkdir -p /opt/car-ai/logs
sudo chown -R $USER:$USER /opt/car-ai

# Clone repository
cd /opt/car-ai
git clone <repository-url> app
cd app
```

### 2. Production Configuration

Create production environment file:

```bash
# Create production environment
cat > .env.prod << EOF
APP_ENV=production
PORT=8000

# API Keys
GEMINI_API_KEY=your_production_gemini_api_key
JWT_SECRET=your_secure_jwt_secret_key_32chars_min
JWT_JWKS_URL=https://your-auth-provider/.well-known/jwks.json

# Database
MONGO_URI=mongodb://admin:${MONGO_ROOT_PASSWORD}@mongo:27017/car_ai_prod?authSource=admin
MONGO_DB=car_ai_prod
MONGO_ROOT_PASSWORD=secure_mongo_password_here

# Cache
REDIS_PASSWORD=secure_redis_password_here

# Monitoring
GRAFANA_ADMIN_PASSWORD=secure_grafana_password
GRAFANA_SECRET_KEY=secure_grafana_secret_key

# Storage
OFFLINE_REPO_DIR=/app/data/offline_repo
MAX_IMAGE_SIZE_MB=10

# Security
ALLOWED_ORIGINS=https://your-domain.com,https://app.your-domain.com
EOF
```

### 3. SSL Certificate Setup

For HTTPS in production:

```bash
# Create SSL directory
mkdir -p config/ssl

# Option 1: Let's Encrypt (recommended)
sudo apt install certbot
sudo certbot certonly --standalone -d your-domain.com -d api.your-domain.com

# Copy certificates
sudo cp /etc/letsencrypt/live/your-domain.com/fullchain.pem config/ssl/cert.pem
sudo cp /etc/letsencrypt/live/your-domain.com/privkey.pem config/ssl/key.pem
sudo chown $USER:$USER config/ssl/*.pem

# Option 2: Self-signed (development only)
openssl req -x509 -newkey rsa:4096 -keyout config/ssl/key.pem -out config/ssl/cert.pem -days 365 -nodes
```

### 4. Production Nginx Configuration

Create production nginx config:

```bash
cat > config/nginx.prod.conf << 'EOF'
events {
    worker_connections 1024;
}

http {
    upstream car_ai_backend {
        server car-ai:8000;
    }

    # Rate limiting
    limit_req_zone $binary_remote_addr zone=api_limit:10m rate=10r/s;
    limit_req_zone $binary_remote_addr zone=detect_limit:10m rate=2r/s;

    # SSL configuration
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES256-GCM-SHA512:DHE-RSA-AES256-GCM-SHA512:ECDHE-RSA-AES256-GCM-SHA384:DHE-RSA-AES256-GCM-SHA384;
    ssl_prefer_server_ciphers off;

    # HTTPS server
    server {
        listen 443 ssl http2;
        server_name your-domain.com api.your-domain.com;

        ssl_certificate /etc/nginx/ssl/cert.pem;
        ssl_certificate_key /etc/nginx/ssl/key.pem;

        # Security headers
        add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload";
        add_header X-Frame-Options DENY;
        add_header X-Content-Type-Options nosniff;
        add_header X-XSS-Protection "1; mode=block";

        client_max_body_size 50M;

        location /inspections/detect {
            limit_req zone=detect_limit burst=5 nodelay;
            proxy_pass http://car_ai_backend;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 120s;
        }

        location / {
            limit_req zone=api_limit burst=20 nodelay;
            proxy_pass http://car_ai_backend;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
        }
    }

    # HTTP to HTTPS redirect
    server {
        listen 80;
        server_name your-domain.com api.your-domain.com;
        return 301 https://$host$request_uri;
    }
}
EOF
```

### 5. Deploy Production Stack

```bash
# Load environment variables
set -a
source .env.prod
set +a

# Deploy with production overrides
docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d

# Verify deployment
curl -k https://your-domain.com/healthz
```

### 6. Setup Monitoring

Configure Grafana dashboards:

```bash
# Access Grafana
open https://your-domain.com:3000

# Login with credentials from .env.prod
# Import dashboard from config/grafana/dashboards/
```

## ☁️ Cloud Deployment

### AWS Deployment

#### Using ECS Fargate

1. **Push Images to ECR**:

```bash
# Build and tag images
docker build -t car-ai --target production .
docker tag car-ai:latest 123456789012.dkr.ecr.us-east-1.amazonaws.com/car-ai:latest

# Push to ECR
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin 123456789012.dkr.ecr.us-east-1.amazonaws.com
docker push 123456789012.dkr.ecr.us-east-1.amazonaws.com/car-ai:latest
```

2. **Create ECS Task Definition**:

```json
{
  "family": "car-ai",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "2048",
  "memory": "4096",
  "executionRoleArn": "arn:aws:iam::123456789012:role/ecsTaskExecutionRole",
  "containerDefinitions": [
    {
      "name": "car-ai",
      "image": "123456789012.dkr.ecr.us-east-1.amazonaws.com/car-ai:latest",
      "portMappings": [{"containerPort": 8000, "protocol": "tcp"}],
      "environment": [
        {"name": "APP_ENV", "value": "production"},
        {"name": "MONGO_URI", "value": "mongodb://documentdb-cluster-endpoint:27017"}
      ],
      "secrets": [
        {"name": "GEMINI_API_KEY", "valueFrom": "arn:aws:ssm:us-east-1:123456789012:parameter/car-ai/gemini-api-key"},
        {"name": "JWT_SECRET", "valueFrom": "arn:aws:ssm:us-east-1:123456789012:parameter/car-ai/jwt-secret"}
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/car-ai",
          "awslogs-region": "us-east-1",
          "awslogs-stream-prefix": "ecs"
        }
      }
    }
  ]
}
```

3. **Create Load Balancer and Service**:

```bash
# Create Application Load Balancer
aws elbv2 create-load-balancer \
  --name car-ai-alb \
  --subnets subnet-12345 subnet-67890 \
  --security-groups sg-12345

# Create ECS service
aws ecs create-service \
  --cluster car-ai-cluster \
  --service-name car-ai-service \
  --task-definition car-ai:1 \
  --desired-count 2 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[subnet-12345,subnet-67890],securityGroups=[sg-12345],assignPublicIp=ENABLED}" \
  --load-balancers "targetGroupArn=arn:aws:elasticloadbalancing:us-east-1:123456789012:targetgroup/car-ai-tg/1234567890123456,containerName=car-ai,containerPort=8000"
```

#### Using Elastic Beanstalk

1. **Create Dockerrun.aws.json**:

```json
{
  "AWSEBDockerrunVersion": 2,
  "containerDefinitions": [
    {
      "name": "car-ai",
      "image": "123456789012.dkr.ecr.us-east-1.amazonaws.com/car-ai:latest",
      "hostname": "car-ai",
      "essential": true,
      "memory": 2048,
      "portMappings": [{"hostPort": 80, "containerPort": 8000}],
      "environment": [
        {"name": "APP_ENV", "value": "production"}
      ]
    }
  ]
}
```

2. **Deploy**:

```bash
# Initialize EB application
eb init car-ai --region us-east-1 --platform docker

# Create environment
eb create production --instance-types t3.large --min-instances 2 --max-instances 10

# Deploy
eb deploy
```

### Google Cloud Platform

#### Using Cloud Run

1. **Build and Push**:

```bash
# Build for Cloud Run
docker build -t gcr.io/your-project-id/car-ai --target production .

# Push to GCR
docker push gcr.io/your-project-id/car-ai
```

2. **Deploy**:

```bash
# Deploy to Cloud Run
gcloud run deploy car-ai \
  --image gcr.io/your-project-id/car-ai \
  --platform managed \
  --region us-central1 \
  --set-env-vars APP_ENV=production \
  --set-env-vars MONGO_URI=mongodb+srv://username:password@cluster.mongodb.net/car_ai_prod \
  --memory 4Gi \
  --cpu 2 \
  --max-instances 10 \
  --allow-unauthenticated
```

#### Using GKE

1. **Create Kubernetes Manifests**:

```yaml
# k8s/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: car-ai
spec:
  replicas: 3
  selector:
    matchLabels:
      app: car-ai
  template:
    metadata:
      labels:
        app: car-ai
    spec:
      containers:
      - name: car-ai
        image: gcr.io/your-project-id/car-ai:latest
        ports:
        - containerPort: 8000
        env:
        - name: APP_ENV
          value: "production"
        - name: GEMINI_API_KEY
          valueFrom:
            secretKeyRef:
              name: car-ai-secrets
              key: gemini-api-key
        resources:
          requests:
            memory: "2Gi"
            cpu: "1"
          limits:
            memory: "4Gi"
            cpu: "2"
---
apiVersion: v1
kind: Service
metadata:
  name: car-ai-service
spec:
  selector:
    app: car-ai
  ports:
  - port: 80
    targetPort: 8000
  type: LoadBalancer
```

2. **Deploy**:

```bash
# Create cluster
gcloud container clusters create car-ai-cluster --num-nodes=3

# Create secrets
kubectl create secret generic car-ai-secrets \
  --from-literal=gemini-api-key="your_key_here" \
  --from-literal=jwt-secret="your_secret_here"

# Deploy
kubectl apply -f k8s/
```

### Azure Container Instances

```bash
# Create resource group
az group create --name car-ai-rg --location eastus

# Create container instance
az container create \
  --resource-group car-ai-rg \
  --name car-ai \
  --image your-registry.azurecr.io/car-ai:latest \
  --cpu 2 \
  --memory 4 \
  --environment-variables APP_ENV=production \
  --secure-environment-variables GEMINI_API_KEY="your_key_here" JWT_SECRET="your_secret_here" \
  --ports 8000 \
  --dns-name-label car-ai-api
```

## 🔧 Post-Deployment Configuration

### 1. Health Monitoring

Set up health check alerts:

```bash
# Create health check script
cat > /opt/car-ai/healthcheck.sh << 'EOF'
#!/bin/bash
HEALTH_URL="https://your-domain.com/healthz"
SLACK_WEBHOOK="your_slack_webhook_url"

if ! curl -f -s $HEALTH_URL > /dev/null; then
    curl -X POST -H 'Content-type: application/json' \
        --data '{"text":"🚨 Car AI service health check failed!"}' \
        $SLACK_WEBHOOK
fi
EOF

chmod +x /opt/car-ai/healthcheck.sh

# Add to crontab
echo "*/5 * * * * /opt/car-ai/healthcheck.sh" | crontab -
```

### 2. Log Rotation

```bash
# Create logrotate config
sudo tee /etc/logrotate.d/car-ai << 'EOF'
/opt/car-ai/logs/*.log {
    daily
    rotate 30
    compress
    delaycompress
    missingok
    notifempty
    create 644 www-data www-data
    postrotate
        docker-compose -f /opt/car-ai/app/docker-compose.yml restart nginx
    endscript
}
EOF
```

### 3. Backup Strategy

```bash
# Create backup script
cat > /opt/car-ai/backup.sh << 'EOF'
#!/bin/bash
BACKUP_DIR="/opt/car-ai/backups"
DATE=$(date +%Y%m%d_%H%M%S)

# Create backup directories
mkdir -p $BACKUP_DIR/{database,images,config}

# Backup MongoDB
docker exec car-ai_mongo_1 mongodump --db car_ai_prod --out /tmp/backup
docker cp car-ai_mongo_1:/tmp/backup $BACKUP_DIR/database/$DATE

# Backup images (offline repo)
tar -czf $BACKUP_DIR/images/$DATE.tar.gz /opt/car-ai/data/offline_repo

# Backup configuration
cp -r /opt/car-ai/app/config $BACKUP_DIR/config/$DATE

# Clean old backups (keep 7 days)
find $BACKUP_DIR -type d -mtime +7 -exec rm -rf {} +

# Upload to cloud storage (optional)
# aws s3 sync $BACKUP_DIR s3://your-backup-bucket/car-ai/
EOF

chmod +x /opt/car-ai/backup.sh

# Schedule daily backups
echo "0 2 * * * /opt/car-ai/backup.sh" | crontab -
```

### 4. SSL Certificate Renewal

For Let's Encrypt certificates:

```bash
# Create renewal script
cat > /opt/car-ai/renew-certs.sh << 'EOF'
#!/bin/bash
certbot renew --quiet
if [ $? -eq 0 ]; then
    cp /etc/letsencrypt/live/your-domain.com/fullchain.pem /opt/car-ai/app/config/ssl/cert.pem
    cp /etc/letsencrypt/live/your-domain.com/privkey.pem /opt/car-ai/app/config/ssl/key.pem
    docker-compose -f /opt/car-ai/app/docker-compose.yml restart nginx
fi
EOF

chmod +x /opt/car-ai/renew-certs.sh

# Schedule monthly renewal
echo "0 3 1 * * /opt/car-ai/renew-certs.sh" | crontab -
```

## 🚨 Troubleshooting

### Common Issues

1. **High Memory Usage**:
   ```bash
   # Check container memory
   docker stats
   
   # Increase memory limits in docker-compose.yml
   deploy:
     resources:
       limits:
         memory: 6G
   ```

2. **Slow Gemini API Response**:
   ```bash
   # Check API quotas
   curl -H "Authorization: Bearer $GEMINI_API_KEY" \
        "https://generativelanguage.googleapis.com/v1/models"
   
   # Monitor metrics
   curl http://localhost:9090/api/v1/query?query=gemini_api_duration_seconds
   ```

3. **Database Connection Issues**:
   ```bash
   # Check MongoDB status
   docker exec car-ai_mongo_1 mongo --eval "db.runCommand({ping: 1})"
   
   # Check network connectivity
   docker exec car-ai_api_1 ping mongo
   ```

### Performance Optimization

1. **Database Indexing**:
   ```bash
   # Connect to MongoDB and create indexes
   docker exec -it car-ai_mongo_1 mongo car_ai_prod
   
   db.inspections.createIndex({"user_id": 1, "created_at": -1})
   db.inspections.createIndex({"vin": 1})
   db.fs.files.createIndex({"metadata.inspection_id": 1})
   ```

2. **Image Optimization**:
   ```bash
   # Configure image processing limits
   MAX_IMAGE_SIZE_MB=8
   MAX_IMAGE_MP=4
   ```

3. **Caching Strategy**:
   ```bash
   # Enable Redis caching
   ENABLE_CACHING=true
   CACHE_TTL_SECONDS=3600
   ```

This comprehensive deployment guide should cover most scenarios for deploying the Car AI Damage Detection Service in various environments.