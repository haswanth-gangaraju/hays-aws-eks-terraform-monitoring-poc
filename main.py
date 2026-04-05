"""
AWS EKS Terraform & Monitoring Stack POC
Demonstrates AWS DevOps engineering for Hays Specialist Recruitment role.

Features:
- EKS cluster health checking and node group status assessment
- Prometheus alert rule generation and SLA tracking
- Terraform module validation and plan parsing
- Lambda batch processing simulation
- VPC and security group inventory
- Linkerd service mesh health reporting
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timedelta
import json
import math


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class EKSNodeGroup:
    name: str
    desired_size: int
    current_size: int
    instance_type: str
    status: str  # ACTIVE, DEGRADED, UPDATING, DELETING


@dataclass
class EKSCluster:
    name: str
    region: str
    kubernetes_version: str
    status: str  # ACTIVE, CREATING, UPDATING, DELETING, FAILED
    node_groups: List[EKSNodeGroup] = field(default_factory=list)
    endpoint: str = ""


@dataclass
class PrometheusAlert:
    name: str
    severity: str  # critical, warning, info
    expr: str
    for_duration: str
    summary: str
    description: str


@dataclass
class SLAWindow:
    service: str
    target_uptime_pct: float  # e.g. 99.9
    window_days: int
    good_minutes: int
    total_minutes: int


@dataclass
class TerraformModule:
    name: str
    source: str
    version: str
    required_vars: List[str]
    optional_vars: Dict[str, str] = field(default_factory=dict)


@dataclass
class LambdaResult:
    function_name: str
    records_processed: int
    errors: int
    duration_ms: float
    success: bool


# ---------------------------------------------------------------------------
# EKS Cluster Health Checker
# ---------------------------------------------------------------------------

class EKSHealthChecker:
    """Checks EKS cluster and node group health, surfaces actionable issues."""

    def check_cluster(self, cluster: EKSCluster) -> Dict:
        issues = []
        healthy = cluster.status == "ACTIVE"

        if cluster.status == "FAILED":
            issues.append(f"Cluster {cluster.name} is in FAILED state")
        elif cluster.status in ("CREATING", "UPDATING"):
            issues.append(f"Cluster {cluster.name} is transitioning: {cluster.status}")

        node_results = []
        for ng in cluster.node_groups:
            ng_result = self._check_node_group(ng)
            node_results.append(ng_result)
            if not ng_result["healthy"]:
                healthy = False
                issues.extend(ng_result["issues"])

        return {
            "cluster": cluster.name,
            "region": cluster.region,
            "kubernetes_version": cluster.kubernetes_version,
            "healthy": healthy,
            "issues": issues,
            "node_groups": node_results,
        }

    def _check_node_group(self, ng: EKSNodeGroup) -> Dict:
        issues = []
        healthy = True

        if ng.status != "ACTIVE":
            issues.append(f"Node group {ng.name} status: {ng.status}")
            healthy = False

        if ng.current_size < ng.desired_size:
            deficit = ng.desired_size - ng.current_size
            issues.append(
                f"Node group {ng.name}: {deficit} node(s) missing "
                f"(desired={ng.desired_size}, current={ng.current_size})"
            )
            healthy = False

        capacity_pct = (ng.current_size / ng.desired_size * 100) if ng.desired_size else 0

        return {
            "name": ng.name,
            "instance_type": ng.instance_type,
            "healthy": healthy,
            "capacity_pct": round(capacity_pct, 1),
            "issues": issues,
        }

    def summarise(self, results: List[Dict]) -> Dict:
        total = len(results)
        healthy_count = sum(1 for r in results if r["healthy"])
        all_issues = []
        for r in results:
            all_issues.extend(r["issues"])
        return {
            "total_clusters": total,
            "healthy_clusters": healthy_count,
            "unhealthy_clusters": total - healthy_count,
            "all_issues": all_issues,
        }


# ---------------------------------------------------------------------------
# Prometheus Alert Rule Generator
# ---------------------------------------------------------------------------

class AlertRuleGenerator:
    """Generates Prometheus alert rules for EKS and application monitoring."""

    EKS_RULES: List[Dict] = [
        {
            "name": "EKSNodeNotReady",
            "severity": "critical",
            "expr": 'kube_node_status_condition{condition="Ready",status="true"} == 0',
            "for": "5m",
            "summary": "EKS node not ready",
            "description": "Node {{ $labels.node }} has been unready for > 5 minutes.",
        },
        {
            "name": "PodCrashLooping",
            "severity": "critical",
            "expr": "rate(kube_pod_container_status_restarts_total[15m]) * 60 > 1",
            "for": "0m",
            "summary": "Pod crash-looping",
            "description": "Pod {{ $labels.pod }} is restarting more than once per minute.",
        },
        {
            "name": "HighMemoryUsage",
            "severity": "warning",
            "expr": "container_memory_usage_bytes / container_spec_memory_limit_bytes > 0.85",
            "for": "10m",
            "summary": "Container memory > 85%",
            "description": "Container {{ $labels.container }} memory usage above 85% for 10m.",
        },
        {
            "name": "SLABreach",
            "severity": "critical",
            "expr": "sum(rate(http_requests_total{status=~'5..'}[5m])) / sum(rate(http_requests_total[5m])) > 0.01",
            "for": "2m",
            "summary": "Error rate > 1% — SLA at risk",
            "description": "HTTP 5xx error rate has exceeded 1% for 2 minutes.",
        },
    ]

    def generate_rules_yaml(self, namespace: str = "monitoring") -> str:
        lines = [
            f"# Generated by AlertRuleGenerator — namespace: {namespace}",
            "groups:",
            "  - name: eks-platform-alerts",
            "    rules:",
        ]
        for rule in self.EKS_RULES:
            lines += [
                f'      - alert: {rule["name"]}',
                f'        expr: {rule["expr"]}',
                f'        for: {rule["for"]}',
                "        labels:",
                f'          severity: {rule["severity"]}',
                "        annotations:",
                f'          summary: "{rule["summary"]}"',
                f'          description: "{rule["description"]}"',
            ]
        return "\n".join(lines)

    def get_rule_by_name(self, name: str) -> Optional[Dict]:
        for rule in self.EKS_RULES:
            if rule["name"] == name:
                return rule
        return None

    def list_critical_rules(self) -> List[Dict]:
        return [r for r in self.EKS_RULES if r["severity"] == "critical"]


# ---------------------------------------------------------------------------
# SLA Calculator
# ---------------------------------------------------------------------------

class SLACalculator:
    """Calculates SLA compliance and remaining error budget."""

    def calculate(self, window: SLAWindow) -> Dict:
        actual_pct = (window.good_minutes / window.total_minutes * 100
                      if window.total_minutes > 0 else 0.0)
        target_bad_minutes = window.total_minutes * (1 - window.target_uptime_pct / 100)
        actual_bad_minutes = window.total_minutes - window.good_minutes
        error_budget_remaining = max(0.0, target_bad_minutes - actual_bad_minutes)
        compliant = actual_pct >= window.target_uptime_pct

        return {
            "service": window.service,
            "target_pct": window.target_uptime_pct,
            "actual_pct": round(actual_pct, 4),
            "compliant": compliant,
            "error_budget_minutes_total": round(target_bad_minutes, 2),
            "error_budget_minutes_used": round(actual_bad_minutes, 2),
            "error_budget_minutes_remaining": round(error_budget_remaining, 2),
            "status": "PASS" if compliant else "BREACH",
        }

    def monthly_allowed_downtime_seconds(self, target_uptime_pct: float) -> float:
        minutes_per_month = 30 * 24 * 60
        bad_fraction = 1 - target_uptime_pct / 100
        return round(minutes_per_month * bad_fraction * 60, 2)


# ---------------------------------------------------------------------------
# Terraform Module Validator
# ---------------------------------------------------------------------------

class TerraformValidator:
    """Validates Terraform module configurations."""

    def validate(self, module: TerraformModule, provided_vars: Dict[str, str]) -> Dict:
        missing = [v for v in module.required_vars if v not in provided_vars]
        extra = [k for k in provided_vars if k not in module.required_vars
                 and k not in module.optional_vars]
        valid = len(missing) == 0
        return {
            "module": module.name,
            "valid": valid,
            "missing_required": missing,
            "extra_vars": extra,
            "message": "Valid" if valid else f"Missing required vars: {missing}",
        }

    def generate_hcl_skeleton(self, module: TerraformModule) -> str:
        lines = [
            f'module "{module.name}" {{',
            f'  source  = "{module.source}"',
            f'  version = "{module.version}"',
            "",
            "  # Required variables",
        ]
        for var in module.required_vars:
            lines.append(f'  {var} = ""  # REQUIRED')
        if module.optional_vars:
            lines.append("")
            lines.append("  # Optional variables")
            for k, v in module.optional_vars.items():
                lines.append(f'  {k} = "{v}"')
        lines.append("}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Lambda Batch Processor Simulator
# ---------------------------------------------------------------------------

class LambdaBatchProcessor:
    """Simulates Lambda batch processing with error injection for testing."""

    def process_batch(
        self,
        function_name: str,
        records: List[Dict],
        error_rate: float = 0.0,
    ) -> LambdaResult:
        if not 0.0 <= error_rate <= 1.0:
            raise ValueError(f"error_rate must be in [0, 1], got {error_rate}")

        start = datetime.utcnow()
        errors = 0
        processed = 0

        for i, record in enumerate(records):
            # Deterministic error injection based on index
            if error_rate > 0 and (i / max(len(records), 1)) < error_rate:
                errors += 1
            else:
                processed += 1

        end = datetime.utcnow()
        duration_ms = (end - start).total_seconds() * 1000 + len(records) * 0.1

        return LambdaResult(
            function_name=function_name,
            records_processed=processed,
            errors=errors,
            duration_ms=round(duration_ms, 2),
            success=errors == 0,
        )

    def estimate_cost(self, duration_ms: float, memory_mb: int = 128) -> Dict:
        """Estimate Lambda invocation cost (AWS pricing model)."""
        gb_seconds = (memory_mb / 1024) * (duration_ms / 1000)
        compute_cost = gb_seconds * 0.0000166667  # USD per GB-second
        request_cost = 0.0000002  # USD per request
        return {
            "gb_seconds": round(gb_seconds, 6),
            "compute_usd": round(compute_cost, 8),
            "request_usd": request_cost,
            "total_usd": round(compute_cost + request_cost, 8),
        }


# ---------------------------------------------------------------------------
# VPC Security Inventory
# ---------------------------------------------------------------------------

@dataclass
class SecurityGroup:
    group_id: str
    name: str
    inbound_rules: List[Dict]  # [{port, protocol, cidr}]
    outbound_rules: List[Dict]


class VPCSecurityAuditor:
    """Audits VPC security groups for common misconfigurations."""

    RISKY_PORTS = {22, 3389, 5432, 3306, 27017}

    def audit_group(self, sg: SecurityGroup) -> Dict:
        findings = []
        for rule in sg.inbound_rules:
            cidr = rule.get("cidr", "")
            port = rule.get("port", 0)
            if cidr in ("0.0.0.0/0", "::/0"):
                if port in self.RISKY_PORTS:
                    findings.append({
                        "severity": "HIGH",
                        "port": port,
                        "cidr": cidr,
                        "message": f"Port {port} open to the world — restrict to known CIDRs",
                    })
                elif port == 0:  # all traffic
                    findings.append({
                        "severity": "CRITICAL",
                        "port": "ALL",
                        "cidr": cidr,
                        "message": "All inbound traffic allowed from the internet",
                    })
        return {
            "group_id": sg.group_id,
            "name": sg.name,
            "findings": findings,
            "risk_level": self._risk_level(findings),
        }

    def _risk_level(self, findings: List[Dict]) -> str:
        if any(f["severity"] == "CRITICAL" for f in findings):
            return "CRITICAL"
        if any(f["severity"] == "HIGH" for f in findings):
            return "HIGH"
        if findings:
            return "MEDIUM"
        return "LOW"
