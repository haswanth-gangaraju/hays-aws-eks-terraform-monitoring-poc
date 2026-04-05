"""
Test suite for hays-aws-eks-terraform-monitoring-poc
Covers: EKS health checking, SLA calculation, alert rule generation,
Terraform validation, Lambda cost estimation, and VPC security auditing.
"""

import pytest
import json
from main import (
    EKSCluster,
    EKSNodeGroup,
    EKSHealthChecker,
    PrometheusAlert,
    AlertRuleGenerator,
    SLAWindow,
    SLACalculator,
    TerraformModule,
    TerraformValidator,
    LambdaBatchProcessor,
    SecurityGroup,
    VPCSecurityAuditor,
)


# ==============================================================================
# Fixtures
# ==============================================================================

@pytest.fixture
def healthy_cluster():
    return EKSCluster(
        name="prod-eks",
        region="eu-west-2",
        kubernetes_version="1.29",
        status="ACTIVE",
        node_groups=[
            EKSNodeGroup("general", desired_size=3, current_size=3,
                         instance_type="t3.medium", status="ACTIVE"),
            EKSNodeGroup("compute", desired_size=2, current_size=2,
                         instance_type="c5.xlarge", status="ACTIVE"),
        ],
        endpoint="https://ABC123.gr7.eu-west-2.eks.amazonaws.com",
    )


@pytest.fixture
def degraded_cluster():
    return EKSCluster(
        name="staging-eks",
        region="eu-west-2",
        kubernetes_version="1.28",
        status="ACTIVE",
        node_groups=[
            EKSNodeGroup("general", desired_size=3, current_size=1,
                         instance_type="t3.medium", status="DEGRADED"),
        ],
    )


@pytest.fixture
def healthy_sla():
    # 30-day window, 99.9% target, 1 minute downtime
    total = 30 * 24 * 60  # 43200
    return SLAWindow(
        service="api-gateway",
        target_uptime_pct=99.9,
        window_days=30,
        good_minutes=total - 1,
        total_minutes=total,
    )


@pytest.fixture
def eks_module():
    return TerraformModule(
        name="eks",
        source="terraform-aws-modules/eks/aws",
        version="~> 20.0",
        required_vars=["cluster_name", "cluster_version", "vpc_id", "subnet_ids"],
        optional_vars={"enable_irsa": "true"},
    )


# ==============================================================================
# Test 1: EKS health checker — healthy cluster passes
# ==============================================================================

def test_healthy_cluster_reports_no_issues(healthy_cluster):
    checker = EKSHealthChecker()
    result = checker.check_cluster(healthy_cluster)
    assert result["healthy"] is True
    assert result["issues"] == []
    assert len(result["node_groups"]) == 2


# ==============================================================================
# Test 2: EKS health checker — degraded node group surfaces issues
# ==============================================================================

def test_degraded_cluster_reports_issues(degraded_cluster):
    checker = EKSHealthChecker()
    result = checker.check_cluster(degraded_cluster)
    assert result["healthy"] is False
    assert len(result["issues"]) >= 1
    # Should mention the node group status
    combined = " ".join(result["issues"])
    assert "general" in combined


# ==============================================================================
# Test 3: Node group capacity percentage is calculated correctly
# ==============================================================================

def test_node_group_capacity_percentage():
    checker = EKSHealthChecker()
    ng = EKSNodeGroup("test", desired_size=4, current_size=3,
                      instance_type="t3.medium", status="ACTIVE")
    result = checker._check_node_group(ng)
    assert result["capacity_pct"] == 75.0
    # Missing 1 node — should flag issue
    assert not result["healthy"]


# ==============================================================================
# Test 4: SLA calculator — compliant window
# ==============================================================================

def test_sla_compliant(healthy_sla):
    calc = SLACalculator()
    result = calc.calculate(healthy_sla)
    assert result["compliant"] is True
    assert result["status"] == "PASS"
    assert result["actual_pct"] > 99.9


# ==============================================================================
# Test 5: SLA calculator — breached window
# ==============================================================================

def test_sla_breach():
    total = 30 * 24 * 60  # 43200 minutes
    window = SLAWindow(
        service="payments",
        target_uptime_pct=99.9,
        window_days=30,
        good_minutes=total - 100,  # 100 minutes downtime > allowed ~43 min
        total_minutes=total,
    )
    calc = SLACalculator()
    result = calc.calculate(window)
    assert result["compliant"] is False
    assert result["status"] == "BREACH"
    assert result["error_budget_minutes_remaining"] == 0.0


# ==============================================================================
# Test 6: Alert rule generator — YAML output contains all rule names
# ==============================================================================

def test_alert_rules_yaml_contains_all_rules():
    gen = AlertRuleGenerator()
    yaml_output = gen.generate_rules_yaml()
    for rule in AlertRuleGenerator.EKS_RULES:
        assert rule["name"] in yaml_output


# ==============================================================================
# Test 7: Alert rule generator — critical rules filter
# ==============================================================================

def test_critical_rules_only():
    gen = AlertRuleGenerator()
    critical = gen.list_critical_rules()
    assert all(r["severity"] == "critical" for r in critical)
    assert len(critical) >= 1
    # EKSNodeNotReady must be critical
    names = [r["name"] for r in critical]
    assert "EKSNodeNotReady" in names


# ==============================================================================
# Test 8: Terraform validator — valid module with all required vars
# ==============================================================================

def test_terraform_valid_module(eks_module):
    validator = TerraformValidator()
    provided = {
        "cluster_name": "prod-eks",
        "cluster_version": "1.29",
        "vpc_id": "vpc-12345",
        "subnet_ids": '["subnet-a", "subnet-b"]',
    }
    result = validator.validate(eks_module, provided)
    assert result["valid"] is True
    assert result["missing_required"] == []


# ==============================================================================
# Test 9: Terraform validator — missing required vars reported
# ==============================================================================

def test_terraform_missing_required_vars(eks_module):
    validator = TerraformValidator()
    provided = {"cluster_name": "dev-eks"}  # missing 3 required vars
    result = validator.validate(eks_module, provided)
    assert result["valid"] is False
    assert "cluster_version" in result["missing_required"]
    assert "vpc_id" in result["missing_required"]
    assert "subnet_ids" in result["missing_required"]


# ==============================================================================
# Test 10: Terraform validator — HCL skeleton generated correctly
# ==============================================================================

def test_terraform_hcl_skeleton(eks_module):
    validator = TerraformValidator()
    hcl = validator.generate_hcl_skeleton(eks_module)
    assert 'module "eks"' in hcl
    assert 'source  = "terraform-aws-modules/eks/aws"' in hcl
    for var in eks_module.required_vars:
        assert var in hcl


# ==============================================================================
# Test 11: Lambda batch processor — full success batch
# ==============================================================================

def test_lambda_batch_all_success():
    processor = LambdaBatchProcessor()
    records = [{"id": i, "data": f"record_{i}"} for i in range(10)]
    result = processor.process_batch("batch-fn", records, error_rate=0.0)
    assert result.success is True
    assert result.records_processed == 10
    assert result.errors == 0


# ==============================================================================
# Test 12: Lambda batch processor — error injection
# ==============================================================================

def test_lambda_batch_with_errors():
    processor = LambdaBatchProcessor()
    records = [{"id": i} for i in range(10)]
    result = processor.process_batch("batch-fn", records, error_rate=0.3)
    assert result.errors > 0
    assert result.success is False
    assert result.records_processed + result.errors == 10


# ==============================================================================
# Test 13: Lambda cost estimation
# ==============================================================================

def test_lambda_cost_estimate():
    processor = LambdaBatchProcessor()
    cost = processor.estimate_cost(duration_ms=500, memory_mb=256)
    assert cost["total_usd"] > 0
    assert "gb_seconds" in cost
    # 256 MB, 0.5 s → 0.125 GB-s
    assert abs(cost["gb_seconds"] - 0.125) < 0.001


# ==============================================================================
# Test 14: VPC security auditor — safe group has no findings
# ==============================================================================

def test_vpc_safe_security_group():
    sg = SecurityGroup(
        group_id="sg-safe001",
        name="eks-nodes",
        inbound_rules=[{"port": 443, "protocol": "tcp", "cidr": "10.0.0.0/16"}],
        outbound_rules=[],
    )
    auditor = VPCSecurityAuditor()
    result = auditor.audit_group(sg)
    assert result["findings"] == []
    assert result["risk_level"] == "LOW"


# ==============================================================================
# Test 15: VPC security auditor — risky open port detected
# ==============================================================================

def test_vpc_risky_open_port():
    sg = SecurityGroup(
        group_id="sg-risky001",
        name="bad-group",
        inbound_rules=[
            {"port": 22, "protocol": "tcp", "cidr": "0.0.0.0/0"},
            {"port": 3306, "protocol": "tcp", "cidr": "0.0.0.0/0"},
        ],
        outbound_rules=[],
    )
    auditor = VPCSecurityAuditor()
    result = auditor.audit_group(sg)
    assert len(result["findings"]) == 2
    assert result["risk_level"] == "HIGH"
    ports = [f["port"] for f in result["findings"]]
    assert 22 in ports
    assert 3306 in ports


# ==============================================================================
# Test 16: EKS health summarise across multiple clusters
# ==============================================================================

def test_health_summarise_multiple_clusters(healthy_cluster, degraded_cluster):
    checker = EKSHealthChecker()
    r1 = checker.check_cluster(healthy_cluster)
    r2 = checker.check_cluster(degraded_cluster)
    summary = checker.summarise([r1, r2])
    assert summary["total_clusters"] == 2
    assert summary["healthy_clusters"] == 1
    assert summary["unhealthy_clusters"] == 1


# ==============================================================================
# Test 17: SLA monthly downtime budget calculation
# ==============================================================================

def test_sla_monthly_downtime_seconds():
    calc = SLACalculator()
    # 99.9% uptime → ~43.2 minutes = ~2592 seconds per month
    secs = calc.monthly_allowed_downtime_seconds(99.9)
    assert 2500 < secs < 2700


# ==============================================================================
# Test 18: Lambda invalid error_rate raises ValueError
# ==============================================================================

def test_lambda_invalid_error_rate():
    processor = LambdaBatchProcessor()
    with pytest.raises(ValueError, match="error_rate"):
        processor.process_batch("fn", [{"id": 1}], error_rate=1.5)


# ==============================================================================
# Test 19: Alert rule lookup by name
# ==============================================================================

def test_alert_rule_lookup():
    gen = AlertRuleGenerator()
    rule = gen.get_rule_by_name("PodCrashLooping")
    assert rule is not None
    assert rule["severity"] == "critical"
    assert "restart" in rule["expr"].lower() or "kube_pod" in rule["expr"]

    missing = gen.get_rule_by_name("NonExistentRule")
    assert missing is None


# ==============================================================================
# Test 20: VPC all-traffic rule triggers CRITICAL
# ==============================================================================

def test_vpc_all_traffic_critical():
    sg = SecurityGroup(
        group_id="sg-crit001",
        name="open-all",
        inbound_rules=[{"port": 0, "protocol": "-1", "cidr": "0.0.0.0/0"}],
        outbound_rules=[],
    )
    auditor = VPCSecurityAuditor()
    result = auditor.audit_group(sg)
    assert result["risk_level"] == "CRITICAL"
    assert any(f["severity"] == "CRITICAL" for f in result["findings"])
