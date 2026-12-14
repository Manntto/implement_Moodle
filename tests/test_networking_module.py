"""
Tests for the Terraform networking module adjustments.
Feature: networking

The .tf files are parsed as plain text with regular expressions (no HCL
dependency).
"""
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

_REPO_ROOT = Path(__file__).parent.parent
TF_ROOT = _REPO_ROOT / "terraform"
NET_DIR = TF_ROOT / "modules" / "networking"
DB_DIR = TF_ROOT / "modules" / "database"
COMPUTE_DIR = TF_ROOT / "modules" / "compute"


@dataclass(frozen=True)
class Subnet:
    address: str
    cidr_var: str
    az_index: int
    is_public: bool

    @property
    def name(self) -> str:
        return self.address.split(".")[1]


EXPECTED_SUBNETS = [
    Subnet("aws_subnet.public", "public_subnet_cidr", 0, True),
    Subnet("aws_subnet.public_az2", "public_subnet_az2_cidr", 1, True),
    Subnet("aws_subnet.private_az1", "private_subnet_az1_cidr", 0, False),
    Subnet("aws_subnet.private_az2", "private_subnet_az2_cidr", 1, False),
]
EXPECTED_OUTPUTS = {
    "vpc_id",
    "public_subnet_ids",
    "private_subnet_ids",
    "ec2_subnet_id",
    "sg_app_id",
    "sg_db_id",
}
LEGACY_NAMES = [
    "public_subnet_id",
    "private_subnet_az1_id",
    "private_subnet_az2_id",
    "security_group_ec2_id",
    "security_group_rds_id",
    "aws_security_group.ec2",
    "aws_security_group.rds",
    "moodle-sg-ec2",
    "moodle-sg-rds",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def strip_comments(text: str) -> str:
    return re.sub(r"(?m)^\s*(#|//).*$", "", text)


def extract_block(text: str, header_regex: str) -> str | None:
    """Return the body (between braces) of the first block whose header matches."""
    m = re.search(header_regex + r"\s*\{", text)
    if not m:
        return None
    start = m.end()
    depth = 1
    i = start
    while i < len(text) and depth:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return text[start : i - 1]


def resource_block(text: str, rtype: str, name: str) -> str | None:
    return extract_block(text, rf'resource\s+"{rtype}"\s+"{name}"')


def nested_blocks(body: str, kind: str) -> list[str]:
    """Return bodies of all nested `kind { ... }` blocks inside body."""
    out = []
    pos = 0
    pattern = re.compile(rf"(?m)^\s*{kind}\s*\{{")
    while True:
        m = pattern.search(body, pos)
        if not m:
            return out
        depth = 1
        i = m.end()
        while i < len(body) and depth:
            if body[i] == "{":
                depth += 1
            elif body[i] == "}":
                depth -= 1
            i += 1
        out.append(body[m.end() : i - 1])
        pos = i


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


@pytest.fixture(scope="module")
def net_main() -> str:
    return strip_comments(read(NET_DIR / "main.tf"))


@pytest.fixture(scope="module")
def net_vars() -> str:
    return strip_comments(read(NET_DIR / "variables.tf"))


@pytest.fixture(scope="module")
def net_outputs() -> str:
    return strip_comments(read(NET_DIR / "outputs.tf"))


def tf_files() -> list[Path]:
    return [
        p
        for p in TF_ROOT.rglob("*.tf")
        if ".terraform" not in p.relative_to(TF_ROOT).parts
    ]


def default_cidr(variables: str, var: str) -> str:
    body = extract_block(variables, rf'variable\s+"{var}"')
    assert body is not None, var
    m = re.search(r'default\s*=\s*"([^"]+)"', body)
    assert m, var
    return m.group(1)


# ---------------------------------------------------------------------------
# Example tests
# ---------------------------------------------------------------------------
OUTPUT_EXPRESSIONS = {
    "vpc_id": "aws_vpc.main.id",
    "public_subnet_ids": "[aws_subnet.public.id,aws_subnet.public_az2.id]",
    "private_subnet_ids": "[aws_subnet.private_az1.id,aws_subnet.private_az2.id]",
    "ec2_subnet_id": "aws_subnet.public.id",
    "sg_app_id": "aws_security_group.sg_app.id",
    "sg_db_id": "aws_security_group.sg_db.id",
}


@pytest.mark.parametrize("name,expr", sorted(OUTPUT_EXPRESSIONS.items()))
def test_output_values(net_outputs: str, name: str, expr: str) -> None:
    body = extract_block(net_outputs, rf'output\s+"{name}"')
    assert body is not None, f"output {name} missing"
    m = re.search(r"value\s*=\s*(.+)", body)
    assert m and squash(m.group(1)) == expr


def test_public_subnet_az2_cidr_variable(net_vars: str) -> None:
    body = extract_block(net_vars, r'variable\s+"public_subnet_az2_cidr"')
    assert body is not None
    assert re.search(r"type\s*=\s*string", body)
    assert default_cidr(net_vars, "public_subnet_az2_cidr") == "10.0.4.0/24"


def test_vpc_igw_and_public_route(net_main: str) -> None:
    vpc = resource_block(net_main, "aws_vpc", "main")
    assert vpc is not None
    assert "var.vpc_cidr" in vpc
    assert re.search(r"enable_dns_support\s*=\s*true", vpc)
    assert re.search(r"enable_dns_hostnames\s*=\s*true", vpc)
    assert default_cidr(strip_comments(read(NET_DIR / "variables.tf")), "vpc_cidr") == "10.0.0.0/16"

    igw = resource_block(net_main, "aws_internet_gateway", "main")
    assert igw is not None and "aws_vpc.main.id" in igw

    rt = resource_block(net_main, "aws_route_table", "public")
    assert rt is not None
    route = nested_blocks(rt, "route")
    assert len(route) == 1
    assert '"0.0.0.0/0"' in route[0]
    assert "aws_internet_gateway.main.id" in route[0]


def test_sg_app_rules(net_main: str) -> None:
    sg = resource_block(net_main, "aws_security_group", "sg_app")
    assert sg is not None
    assert re.search(r'name\s*=\s*"moodle-sg-app"', sg)
    assert re.search(r'Name\s*=\s*"sg-app"', sg)
    ingress = nested_blocks(sg, "ingress")
    http = [i for i in ingress if re.search(r"from_port\s*=\s*80\b", i)]
    ssh = [i for i in ingress if re.search(r"from_port\s*=\s*22\b", i)]
    assert len(http) == 1 and '"0.0.0.0/0"' in http[0] and '"tcp"' in http[0]
    assert len(ssh) == 1 and "var.allowed_ssh_cidr" in ssh[0] and '"tcp"' in ssh[0]
    egress = nested_blocks(sg, "egress")
    assert len(egress) == 1
    assert '"-1"' in egress[0] and '"0.0.0.0/0"' in egress[0]


def test_sg_db_rules(net_main: str) -> None:
    sg = resource_block(net_main, "aws_security_group", "sg_db")
    assert sg is not None
    assert re.search(r'name\s*=\s*"moodle-sg-db"', sg)
    assert re.search(r'Name\s*=\s*"sg-db"', sg)
    ingress = nested_blocks(sg, "ingress")
    assert len(ingress) == 1
    assert re.search(r"from_port\s*=\s*5432\b", ingress[0])
    assert re.search(r"to_port\s*=\s*5432\b", ingress[0])
    egress = nested_blocks(sg, "egress")
    assert len(egress) == 1
    assert '"-1"' in egress[0] and '"0.0.0.0/0"' in egress[0]


def test_database_module_variables() -> None:
    variables = strip_comments(read(DB_DIR / "variables.tf"))
    main = strip_comments(read(DB_DIR / "main.tf"))
    body = extract_block(variables, r'variable\s+"private_subnet_ids"')
    assert body is not None and re.search(r"type\s*=\s*list\(string\)", body)
    assert "private_subnet_az1_id" not in variables
    assert "private_subnet_az2_id" not in variables
    sg = resource_block(main, "aws_db_subnet_group", "main")
    assert sg is not None
    assert re.search(r"subnet_ids\s*=\s*var\.private_subnet_ids", sg)
    assert "var.security_group_id" in main


def test_compute_module_variables() -> None:
    variables = strip_comments(read(COMPUTE_DIR / "variables.tf"))
    main = strip_comments(read(COMPUTE_DIR / "main.tf"))
    for var in ("subnet_id", "security_group_id"):
        assert extract_block(variables, rf'variable\s+"{var}"') is not None
        assert f"var.{var}" in main


# ---------------------------------------------------------------------------
# Property tests
# ---------------------------------------------------------------------------
# Feature: networking, Property 1: Nomes legados ausentes
# **Validates: Requirements 1.7, 4.9**
@given(legacy=st.sampled_from(LEGACY_NAMES), path=st.sampled_from(tf_files()))
@settings(max_examples=100)
def test_property_1_legacy_names_absent(legacy: str, path: Path) -> None:
    pattern = r"(?<![\w.-])" + re.escape(legacy) + r"(?![\w-])"
    assert re.search(pattern, read(path)) is None, f"{legacy} found in {path}"


# Feature: networking, Property 2: Toda subnet pública está associada à route table pública
# **Validates: Requirements 2.3, 3.4**
@given(subnet=st.sampled_from([s for s in EXPECTED_SUBNETS if s.is_public]))
@settings(max_examples=100)
def test_property_2_public_subnets_associated(subnet: Subnet) -> None:
    text = strip_comments(read(NET_DIR / "main.tf"))
    found = False
    for m in re.finditer(r'resource\s+"aws_route_table_association"\s+"(\w+)"', text):
        body = resource_block(text, "aws_route_table_association", m.group(1)) or ""
        if (
            re.search(rf"subnet_id\s*=\s*{re.escape(subnet.address)}\.id", body)
            and re.search(r"route_table_id\s*=\s*aws_route_table\.public\.id", body)
        ):
            found = True
    assert found, subnet.address


# Feature: networking, Property 3: Subnets privadas não têm rota para a internet
# **Validates: Requirements 3.5**
@given(subnet=st.sampled_from([s for s in EXPECTED_SUBNETS if not s.is_public]))
@settings(max_examples=100)
def test_property_3_private_subnets_no_internet_route(subnet: Subnet) -> None:
    text = strip_comments(read(NET_DIR / "main.tf"))
    # Route tables that route to the IGW
    igw_tables = set()
    for m in re.finditer(r'resource\s+"aws_route_table"\s+"(\w+)"', text):
        body = resource_block(text, "aws_route_table", m.group(1)) or ""
        if "aws_internet_gateway." in body:
            igw_tables.add(f"aws_route_table.{m.group(1)}.id")
    assert "aws_route_table.public.id" in igw_tables
    for m in re.finditer(r'resource\s+"aws_route_table_association"\s+"(\w+)"', text):
        body = resource_block(text, "aws_route_table_association", m.group(1)) or ""
        if re.search(rf"subnet_id\s*=\s*{re.escape(subnet.address)}\.id", body):
            rt = re.search(r"route_table_id\s*=\s*(\S+)", body)
            assert rt and rt.group(1) not in igw_tables
    # The main route table must not be overridden with an IGW route either
    assert "aws_main_route_table_association" not in text
    assert "aws_route\"" not in text


# Feature: networking, Property 4: Subnets preservam endereço e atributos
# **Validates: Requirements 2.2, 2.4**
@given(subnet=st.sampled_from(EXPECTED_SUBNETS))
@settings(max_examples=100)
def test_property_4_subnet_address_and_attributes(subnet: Subnet) -> None:
    text = strip_comments(read(NET_DIR / "main.tf"))
    body = resource_block(text, "aws_subnet", subnet.name)
    assert body is not None, subnet.address
    assert not re.search(r"\b(count|for_each)\s*=", body)
    assert re.search(rf"cidr_block\s*=\s*var\.{subnet.cidr_var}\b", body)
    assert re.search(
        rf"availability_zone\s*=\s*data\.aws_availability_zones\.available\.names\[{subnet.az_index}\]",
        body,
    )
    has_public_ip = re.search(r"map_public_ip_on_launch\s*=\s*true", body) is not None
    assert has_public_ip == subnet.is_public


# Feature: networking, Property 5: CIDRs padrão são válidos e disjuntos
# **Validates: Requirements 2.1, 2.4, 3.1**
@given(pair=st.sampled_from([(a, b) for a in EXPECTED_SUBNETS for b in EXPECTED_SUBNETS if a != b]))
@settings(max_examples=100)
def test_property_5_default_cidrs_disjoint(pair: tuple[Subnet, Subnet]) -> None:
    variables = strip_comments(read(NET_DIR / "variables.tf"))
    vpc = ipaddress.ip_network(default_cidr(variables, "vpc_cidr"))
    a = ipaddress.ip_network(default_cidr(variables, pair[0].cidr_var))
    b = ipaddress.ip_network(default_cidr(variables, pair[1].cidr_var))
    assert not a.overlaps(b)
    assert a.subnet_of(vpc) and b.subnet_of(vpc)


# Feature: networking, Property 6: Ingress do SG_DB só por referência de SG
# **Validates: Requirements 4.6, 4.8**
@given(data=st.data())
@settings(max_examples=100)
def test_property_6_sg_db_ingress_by_sg_reference(data: st.DataObject) -> None:
    text = strip_comments(read(NET_DIR / "main.tf"))
    sg = resource_block(text, "aws_security_group", "sg_db")
    assert sg is not None
    ingress = nested_blocks(sg, "ingress")
    assert ingress
    block = data.draw(st.sampled_from(ingress))
    assert re.search(r"security_groups\s*=\s*\[\s*aws_security_group\.sg_app\.id\s*\]", block)
    assert "cidr_blocks" not in block


# Feature: networking, Property 7: Referências à rede na raiz existem como outputs
# **Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 5.4, 5.5, 5.6, 6.1, 6.2, 6.4**
EXPECTED_WIRING = [
    ("database", "vpc_id", "vpc_id"),
    ("database", "private_subnet_ids", "private_subnet_ids"),
    ("database", "security_group_id", "sg_db_id"),
    ("compute", "subnet_id", "ec2_subnet_id"),
    ("compute", "security_group_id", "sg_app_id"),
]


@given(wiring=st.sampled_from(EXPECTED_WIRING))
@settings(max_examples=100)
def test_property_7_root_references_match_outputs(wiring: tuple[str, str, str]) -> None:
    root = strip_comments(read(TF_ROOT / "main.tf"))
    outputs = strip_comments(read(NET_DIR / "outputs.tf"))
    declared = set(re.findall(r'output\s+"(\w+)"', outputs))
    assert declared == EXPECTED_OUTPUTS
    referenced = set(re.findall(r"module\.networking\.(\w+)", root))
    assert referenced <= EXPECTED_OUTPUTS
    module, arg, output = wiring
    body = extract_block(root, rf'module\s+"{module}"')
    assert body is not None
    assert re.search(rf"\b{arg}\s*=\s*module\.networking\.{output}\b", body)


# Feature: networking, Property 8: Restrições do Learner Lab
# **Validates: Requirements 8.2, 8.3, 8.4**
@given(path=st.sampled_from(sorted(NET_DIR.glob("*.tf"))))
@settings(max_examples=100)
def test_property_8_learner_lab_restrictions(path: Path) -> None:
    text = strip_comments(read(path))
    for rtype in re.findall(r'resource\s+"(\w+)"', text):
        assert not rtype.startswith("aws_iam_")
        assert rtype != "aws_nat_gateway"
    for m in re.finditer(r'resource\s+"aws_security_group"\s+"(\w+)"', text):
        body = resource_block(text, "aws_security_group", m.group(1)) or ""
        name = re.search(r'(?m)^\s*name\s*=\s*"([^"]*)"', body)
        assert name and not name.group(1).startswith("sg-")
