# AWS EKS Terraform & Monitoring Stack POC

A proof-of-concept demonstrating production-grade AWS DevOps engineering: Terraform-provisioned EKS cluster with Linkerd service mesh, Prometheus/Grafana observability stack, Azure DevOps CI/CD pipeline, serverless Lambda processing, and comprehensive VPC/WAF networking security.

## What This Demonstrates

- **AWS EKS cluster management** with Terraform, Helm, and kubectl
- **Linkerd service mesh** — mTLS encryption, observability, traffic shaping
- **Terraform IaC** — modular AWS infrastructure (VPC, EKS, Aurora, DynamoDB, Lambda)
- **Prometheus & Grafana** — full observability stack with custom dashboards
- **Azure DevOps CI/CD** — multi-stage pipeline (Terraform, Docker, Helm, Ansible)
- **Serverless** — AWS Lambda with CloudFormation for batch processing
- **Security** — VPC security groups, Nginx ingress, AWS WAF rule sets
- **Databases** — DynamoDB, Aurora, Redshift with automated operations
- **Linux/Bash scripting** — operational automation and system administration

## Repository Structure

```
hays-aws-eks-terraform-monitoring-poc/
├── .azure-pipelines/
│   └── azure-pipelines.yml         # Azure DevOps multi-stage pipeline
├── terraform/
│   ├── modules/
│   │   ├── vpc/                    # VPC with public/private subnets
│   │   ├── eks/                    # EKS cluster with managed node groups
│   │   ├── aurora/                 # Aurora PostgreSQL cluster
│   │   ├── dynamodb/               # DynamoDB tables with autoscaling
│   │   ├── lambda/                 # Lambda functions with CloudFormation
│   │   └── waf/                    # AWS WAF v2 web ACL rules
│   ├── environments/
│   │   ├── dev/
│   │   └── prod/
│   └── variables.tf
├── kubernetes/
│   ├── linkerd/
│   │   ├── install.sh              # Linkerd CLI install & cluster setup
│   │   └── mesh-config.yaml        # Linkerd control plane config
│   ├── nginx-ingress/
│   │   └── values.yaml             # Nginx ingress controller Helm values
│   └── namespaces.yaml
├── helm/
│   └── app-chart/
│       ├── Chart.yaml
│       ├── values.yaml
│       └── templates/
│           ├── deployment.yaml     # Linkerd-annotated deployment
│           ├── service.yaml
│           └── hpa.yaml            # CPU-based autoscaling
├── monitoring/
│   ├── prometheus-values.yaml      # kube-prometheus-stack Helm values
│   ├── grafana-dashboards/
│   │   ├── eks-cluster.json        # EKS infrastructure dashboard
│   │   ├── linkerd-mesh.json       # Linkerd service mesh dashboard
│   │   └── app-metrics.json        # Application SLI dashboard
│   └── alerts/
│       ├── pod-alerts.yaml         # Pod crash/OOM alert rules
│       └── sla-alerts.yaml         # SLA breach alert rules
├── lambda/
│   ├── batch_processor/
│   │   ├── handler.py              # Lambda function handler
│   │   └── requirements.txt
│   └── cloudformation.yaml         # Lambda deployment template
├── ansible/
│   └── playbooks/
│       ├── configure_nodes.yml     # Node group configuration
│       └── security_hardening.yml  # Linux security hardening
├── scripts/
│   ├── bootstrap-cluster.sh        # Cluster bootstrap (Linkerd, monitoring)
│   ├── rotate-credentials.sh       # AWS credentials rotation
│   └── health-check.sh             # End-to-end health verification
├── tests/
│   ├── test_terraform.py           # Terraform unit tests (pytest-terraform)
│   └── test_infrastructure.py      # Infrastructure integration tests
├── requirements.txt
├── .gitignore
└── README.md
```

## Architecture

```
┌──────────────────────────────────────────────────┐
│                    AWS Region                      │
│  ┌──────────────────────────────────────────────┐  │
│  │                  VPC                          │  │
│  │  ┌─────────────┐    ┌───────────────────┐   │  │
│  │  │ Public       │    │ Private Subnets   │   │  │
│  │  │ Subnets     │    │                   │   │  │
│  │  │  ALB        │    │  EKS Node Groups  │   │  │
│  │  │  WAF        │────▶  + Linkerd Mesh   │   │  │
│  │  │  Nginx      │    │  + Prometheus     │   │  │
│  │  └─────────────┘    │  + Grafana        │   │  │
│  │                      │                   │   │  │
│  │                      │  Aurora  DynamoDB │   │  │
│  │                      └───────────────────┘   │  │
│  │                                               │  │
│  │  Lambda (batch) ◀── SQS ◀── EKS Services   │  │
│  └──────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────┘
         ▲
Azure DevOps Pipeline (Terraform + Helm + Ansible)
```

## Prerequisites

- AWS account with appropriate IAM permissions
- Terraform >= 1.5.0
- AWS CLI >= 2.x configured
- kubectl >= 1.28
- Helm >= 3.12
- Linkerd CLI >= 2.14
- Ansible >= 2.14

## Quick Start

### 1. Provision AWS Infrastructure

```bash
cd terraform/environments/dev
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

### 2. Configure kubectl and Install Linkerd

```bash
aws eks update-kubeconfig --name dev-eks-cluster --region eu-west-2
chmod +x kubernetes/linkerd/install.sh
./kubernetes/linkerd/install.sh
```

### 3. Deploy Monitoring Stack

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm upgrade --install prometheus prometheus-community/kube-prometheus-stack \
  --namespace monitoring \
  --create-namespace \
  --values monitoring/prometheus-values.yaml
```

### 4. Deploy Application

```bash
helm upgrade --install app-release ./helm/app-chart \
  --namespace app \
  --create-namespace \
  --set image.tag=$(git rev-parse --short HEAD)
```

### 5. Run Tests

```bash
pip install -r requirements.txt
pytest tests/ -v
```

## Key Design Decisions

### Linkerd Service Mesh
All application pods are annotated with `linkerd.io/inject: enabled` for automatic mTLS. The Linkerd Viz extension provides real-time traffic metrics feeding into Grafana dashboards.

### Modular Terraform
Infrastructure is split into independent modules callable from any environment config. State is stored in S3 with DynamoDB locking to prevent concurrent apply conflicts.

### Azure DevOps Pipeline Stages
1. **Validate** — `terraform fmt`, `terraform validate`, `ansible-lint`
2. **Test** — pytest infrastructure unit tests
3. **Plan** — Terraform plan with output artefact
4. **Build** — Docker multi-stage build + ECR push
5. **Deploy** — `terraform apply`, `helm upgrade`, Ansible configuration
6. **Verify** — Linkerd health check, Prometheus scrape validation, smoke tests

### AWS WAF Rules
Custom WAF rules block SQL injection, XSS, and rate-limit patterns. Rules are managed via Terraform with automated deployment to the ALB web ACL.

## Author

Haswanth Varma Gangaraju — [GitHub](https://github.com/haswanth-gangaraju)
