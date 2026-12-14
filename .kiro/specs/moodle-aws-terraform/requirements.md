# Requirements Document

## Introduction

This document specifies the requirements for implementing the Moodle AWS infrastructure challenge. The feature covers four delivery areas: (1) Terraform modules that provision a complete, working AWS environment for Moodle 4.x; (2) an EC2 user-data script that bootstraps Docker and starts Moodle automatically at instance boot; (3) the architecture design document that records all technical decisions; and (4) the `terraform-plan.yml` GitHub Actions workflow that validates the Terraform code in CI.

The environment target is **AWS Learn Lab** (AWS Academy), which carries hard permission restrictions: no IAM role/user creation, no Route 53, no ACM, no CloudFront. All infrastructure must stay within those boundaries.

---

## Glossary

- **Terraform_Module**: A self-contained directory of `.tf` files (`main.tf`, `variables.tf`, `outputs.tf`) that declares a reusable group of AWS resources.
- **Networking_Module**: The Terraform module at `terraform/modules/networking/` responsible for VPC, subnets, Internet Gateway, Route Tables, and Security Groups.
- **Compute_Module**: The Terraform module at `terraform/modules/compute/` responsible for the EC2 instance, key pair, and LabRole attachment.
- **Database_Module**: The Terraform module at `terraform/modules/database/` responsible for the RDS instance and its subnet group.
- **Root_Module**: The top-level Terraform configuration at `terraform/` that calls the three child modules and wires their outputs together.
- **User_Data_Script**: The shell script `terraform/modules/compute/user_data.sh` executed by EC2 at first boot to install Docker and start Moodle.
- **LabRole**: The pre-existing AWS IAM instance profile `LabRole` present in every AWS Learn Lab environment; must be referenced via `data "aws_iam_instance_profile"`, never created as a resource.
- **Security_Group_EC2**: The AWS security group attached to the EC2 instance that allows inbound TCP 80 and TCP 22.
- **Security_Group_RDS**: The AWS security group attached to the RDS instance that allows inbound TCP 5432 only from Security_Group_EC2.
- **Health_Check_Script**: The shell script `scripts/health-check.sh` that verifies the Moodle HTTP endpoint returns a successful response.
- **Architecture_Document**: The file `docs/architecture-design.md` produced by the student from the template, containing the Mermaid diagram, component descriptions, design decisions, and cost estimate.
- **CI_Workflow**: A GitHub Actions YAML file under `.github/workflows/` that runs automated checks on repository changes.
- **Terraform_Plan_Workflow**: The CI_Workflow file `.github/workflows/terraform-plan.yml` that executes `terraform init` and `terraform plan` against the student's AWS credentials.

---

## Requirements

### Requirement 1: Networking Module

**User Story:** As a student, I want to provision the foundational network infrastructure on AWS, so that the EC2 instance and RDS database are reachable with correct isolation.

#### Acceptance Criteria

1. THE Networking_Module SHALL declare an `aws_vpc` resource with CIDR block `10.0.0.0/16` and `enable_dns_hostnames = true`.
2. THE Networking_Module SHALL declare a public subnet with CIDR `10.0.1.0/24` in availability zone `us-east-1a` and `map_public_ip_on_launch = true`.
3. THE Networking_Module SHALL declare a private subnet with CIDR `10.0.2.0/24` in availability zone `us-east-1a` for the RDS primary placement.
4. THE Networking_Module SHALL declare a second private subnet with CIDR `10.0.3.0/24` in availability zone `us-east-1b` to satisfy the `aws_db_subnet_group` two-AZ requirement.
5. THE Networking_Module SHALL declare an `aws_internet_gateway` attached to the VPC.
6. THE Networking_Module SHALL declare an `aws_route_table` with a route `0.0.0.0/0` pointing to the Internet Gateway, associated with the public subnet.
7. THE Networking_Module SHALL declare Security_Group_EC2 with inbound rules permitting TCP 80 from `0.0.0.0/0` and TCP 22 from the CIDR value supplied by the input variable `allowed_ssh_cidr`, and an unrestricted egress rule.
8. THE Networking_Module SHALL declare Security_Group_RDS with an inbound rule permitting TCP 5432 sourced exclusively from Security_Group_EC2, no additional inbound rules, and an unrestricted egress rule.
9. IF `terraform validate` is run against the Networking_Module, THEN THE Networking_Module SHALL produce zero errors.
10. THE Networking_Module SHALL declare output values in `outputs.tf` with the names `vpc_id`, `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id`, and `security_group_rds_id`, each resolving to the corresponding resource ID.

---

### Requirement 2: Compute Module

**User Story:** As a student, I want to provision the EC2 instance with an automated Moodle setup, so that the application starts without manual intervention after `terraform apply`.

#### Acceptance Criteria

1. THE Compute_Module SHALL declare an `aws_instance` resource with instance type `t3.medium`, resolved using a `data "aws_ami"` data source filtered by owner `amazon`, architecture `x86_64`, and a name pattern matching Amazon Linux 2023 in `us-east-1`.
2. THE Compute_Module SHALL place the EC2 instance in the public subnet and attach Security_Group_EC2.
3. THE Compute_Module SHALL reference LabRole using `data "aws_iam_instance_profile" "lab_role"` and attach it as the instance's IAM instance profile.
4. IF the Compute_Module declares any `resource "aws_iam_role"` or `resource "aws_iam_instance_profile"` block, THEN `terraform validate` SHALL fail — this pattern is prohibited by the AWS Learn Lab restrictions.
5. THE Compute_Module SHALL declare an `aws_key_pair` resource and accept the public key material via an input variable of `type = string` with no default value, so that omitting the variable produces a validation error.
6. THE Compute_Module SHALL pass the User_Data_Script to the EC2 instance via `user_data = templatefile(...)`, rendering the five RDS connection variables (hostname, port, database name, username, password) into the script at Terraform plan time, leaving no unresolved `${var.*}` placeholders in the rendered output.
7. THE Compute_Module SHALL export the EC2 public DNS name as an output value named `instance_public_dns`.
8. IF `terraform validate` is run against the Compute_Module, THEN THE Compute_Module SHALL produce zero errors and zero warnings.

---

### Requirement 3: User Data Script

**User Story:** As a student, I want the EC2 instance to configure itself on first boot, so that Moodle is accessible via HTTP without any manual SSH session.

#### Acceptance Criteria

1. WHEN the EC2 instance boots for the first time, THE User_Data_Script SHALL install Docker Engine version 24 or higher using the Amazon Linux 2023 package manager (`dnf`).
2. WHEN the EC2 instance boots for the first time, THE User_Data_Script SHALL install Docker Compose v2 as a Docker CLI plugin (or standalone binary).
3. WHEN Docker Engine and Docker Compose v2 are both successfully installed, THE User_Data_Script SHALL execute `docker compose up -d` to start the Moodle and PostgreSQL containers in detached mode.
4. THE User_Data_Script SHALL pass the RDS endpoint, database name, database user, and database password to the Moodle container via environment variables rendered by `templatefile()` at Terraform plan time.
5. IF the Docker Engine installation step exits with a non-zero status code, THEN THE User_Data_Script SHALL abort execution, log the error to `/var/log/user-data.log`, and leave no partially started containers.
6. IF the `docker compose up -d` command exits with a non-zero status code, THEN THE User_Data_Script SHALL log the error and the failing container name to `/var/log/user-data.log` and abort.
7. WHEN the User_Data_Script completes successfully, THE Health_Check_Script SHALL return exit code `0` within 300 seconds of script completion, polling the EC2 public DNS on port 80 at 10-second intervals (maximum 30 attempts).

---

### Requirement 4: Database Module

**User Story:** As a student, I want to provision a managed PostgreSQL database on RDS, so that Moodle's data persists independently of the EC2 instance lifecycle.

#### Acceptance Criteria

1. THE Database_Module SHALL declare an `aws_db_subnet_group` referencing both private subnets (one in `us-east-1a` and one in `us-east-1b`), with subnet IDs accepted as input variables.
2. THE Database_Module SHALL declare an `aws_db_instance` with engine `postgres`, engine version `15`, instance class `db.t3.micro`, and allocated storage of `20` GB with storage type `gp2`.
3. THE Database_Module SHALL set `publicly_accessible = false` on the RDS instance so that the database is unreachable from the internet.
4. THE Database_Module SHALL attach Security_Group_RDS to the RDS instance.
5. THE Database_Module SHALL accept database name, username, and password as input variables, with both `username` and `password` marked `sensitive = true`.
6. THE Database_Module SHALL export the RDS instance hostname (the `address` attribute, excluding port) as an output value consumed by the Compute_Module.
7. THE Database_Module SHALL set `backup_retention_period` to a minimum of `1` day on the RDS instance.
8. THE Database_Module SHALL set `skip_final_snapshot = true` on the RDS instance to allow resource destruction without blocking on a final snapshot.
9. IF `terraform validate` is run against the Database_Module, THEN THE Database_Module SHALL produce zero errors.

---

### Requirement 5: Root Terraform Module

**User Story:** As a student, I want a single entry point that assembles all modules, so that `terraform apply` from the `terraform/` directory provisions the complete environment.

#### Acceptance Criteria

1. THE Root_Module SHALL declare a `versions.tf` with a required AWS provider version constraint `~> 5.0` and a Terraform version constraint `>= 1.5`.
2. THE Root_Module SHALL call the Networking_Module, Compute_Module, and Database_Module, wiring the outputs `vpc_id`, `public_subnet_id`, and `security_group_ec2_id` from Networking_Module to Compute_Module, and the outputs `vpc_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, and `security_group_rds_id` from Networking_Module to Database_Module.
3. THE Root_Module SHALL declare a `variables.tf` file containing at minimum the variables `aws_region`, `public_key_material`, `db_username`, `db_password`, `db_name`, and `allowed_ssh_cidr`, with no sensitive value hardcoded in any `.tf` file in the repository's HEAD commit.
4. THE Root_Module SHALL declare an `outputs.tf` that surfaces the EC2 public DNS name and RDS endpoint for use after `terraform apply`.
5. WHEN `terraform validate` is run in the `terraform/` directory, THE Root_Module SHALL produce zero errors.
6. WHEN `terraform plan` is run with valid AWS Learn Lab credentials, THE Root_Module SHALL exit with status code `0` and produce zero errors.

---

### Requirement 6: Terraform Plan CI Workflow

**User Story:** As a student, I want the `terraform-plan.yml` workflow to execute `terraform plan` automatically, so that I get CI feedback on infrastructure changes without running commands locally.

#### Acceptance Criteria

1. THE file `.github/workflows/terraform-plan.yml` SHALL declare `workflow_dispatch` as its sole trigger, allowing manual execution from the GitHub Actions UI.
2. WHEN the workflow runs, THE Terraform_Plan_Workflow SHALL check out the repository using `actions/checkout@v4`.
3. WHEN the workflow runs, THE Terraform_Plan_Workflow SHALL configure AWS credentials using `aws-actions/configure-aws-credentials@v4` reading `aws-access-key-id` from secret `AWS_ACCESS_KEY_ID`, `aws-secret-access-key` from secret `AWS_SECRET_ACCESS_KEY`, and `aws-session-token` from secret `AWS_SESSION_TOKEN`.
4. WHEN the workflow runs, THE Terraform_Plan_Workflow SHALL install the Terraform CLI using `hashicorp/setup-terraform@v3`.
5. WHEN the workflow runs and `terraform init` exits with status code `0`, THE Terraform_Plan_Workflow SHALL execute `terraform plan` with working directory set to `terraform/`.
6. IF `terraform init` or `terraform plan` exits with a non-zero status code, THEN THE Terraform_Plan_Workflow SHALL fail the job and surface the full error output in the step logs.
7. THE Terraform_Plan_Workflow SHALL contain no `if: false` guards or placeholder steps in the final implementation.

---

### Requirement 7: Architecture Design Document

**User Story:** As a student, I want to produce a complete architecture design document, so that my technical decisions are recorded and the mandatory eliminatory deliverable is satisfied.

#### Acceptance Criteria

1. THE Architecture_Document SHALL exist at the path `docs/architecture-design.md` in the repository root.
2. THE Architecture_Document SHALL contain a Mermaid diagram where every node (VPC, public subnet, two private subnets, Internet Gateway, Route Table, EC2 instance, RDS instance, Security_Group_EC2, Security_Group_RDS, external Internet) is present and every connection arrow is labeled and directional, showing the external access flow Internet → IGW → EC2 → RDS.
3. THE Architecture_Document SHALL contain a "Decisões de Design" section with a table where each row for EC2 instance type, RDS engine, RDS instance class, EC2 AMI, network topology, and IAM access approach contains a non-empty, non-TODO, non-TBD rationale of at least one complete sentence.
4. THE Architecture_Document SHALL contain a "Componentes" section describing VPC, subnets, Internet Gateway, Route Table, Security_Group_EC2, Security_Group_RDS, EC2 instance, and RDS instance.
5. THE Architecture_Document SHALL contain a "Custo Estimado" section with a cost table where each row for EC2, RDS, EBS storage, and data transfer contains a numeric value, a total row is present, and the section includes a syntactically valid URL pointing to an AWS Pricing Calculator estimate.
6. IF the Architecture_Document contains any string matching the regex `<!--\s*TODO:`, THEN THE Architecture_Document SHALL be considered incomplete and ineligible for the Categoria 4 score.

---

### Requirement 8: Security Practices

**User Story:** As a student, I want the infrastructure to follow security best practices, so that credentials are protected and the network attack surface is minimized.

#### Acceptance Criteria

1. THE Root_Module SHALL declare the database password variable with `sensitive = true` so that Terraform suppresses the value in plan and apply output.
2. THE Networking_Module SHALL restrict the SSH inbound rule on Security_Group_EC2 to the CIDR value of the `allowed_ssh_cidr` input variable, whose default value SHALL NOT be `0.0.0.0/0`.
3. THE Database_Module SHALL set `publicly_accessible = false` on the RDS instance.
4. THE Root_Module's HEAD commit SHALL contain no hardcoded AWS credentials, database passwords, or private key material in any `.tf`, `.tfvars`, or `.sh` file.
5. WHEN the Health_Check_Script is run against the deployed EC2 public DNS, THE Health_Check_Script SHALL receive HTTP status code `200` on port 80, confirming Moodle is responding.
