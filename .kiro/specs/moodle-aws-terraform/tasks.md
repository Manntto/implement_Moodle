# Implementation Plan: Moodle AWS Terraform

## Overview

Este plano implementa a infraestrutura Moodle na AWS em 4 etapas incrementais (Etapas 2–5), cada uma com critério de aceitação verificável via `terraform validate` / `terraform plan`. A Etapa 1 (Docker local) já foi concluída e não está incluída.

A linguagem de implementação é **HCL (Terraform)** para os módulos de infraestrutura, **Bash** para o `user_data.sh`, **YAML** para o workflow de CI/CD e **Markdown** para a documentação.

## Tasks

- [ ] 1. Etapa 2 — Módulo Networking
  - [ ] 1.1 Criar `terraform/versions.tf` com restrições de provider e versão do Terraform
    - Declarar `required_providers` com `aws ~> 5.0`
    - Declarar `required_version = ">= 1.5"`
    - _Requirements: 5.1_

  - [ ] 1.2 Criar `terraform/modules/networking/variables.tf`
    - Declarar variáveis: `vpc_cidr` (default `10.0.0.0/16`), `public_subnet_cidr` (default `10.0.1.0/24`), `private_subnet_az1_cidr` (default `10.0.2.0/24`), `private_subnet_az2_cidr` (default `10.0.3.0/24`), `allowed_ssh_cidr` (string, sem default `0.0.0.0/0`)
    - _Requirements: 1.7, 8.2_

  - [ ] 1.3 Criar `terraform/modules/networking/main.tf` com todos os recursos de rede
    - Declarar `aws_vpc` com CIDR `10.0.0.0/16` e `enable_dns_hostnames = true`
    - Declarar subnet pública `10.0.1.0/24` em `us-east-1a` com `map_public_ip_on_launch = true`
    - Declarar subnet privada A `10.0.2.0/24` em `us-east-1a` (sem rota para IGW)
    - Declarar subnet privada B `10.0.3.0/24` em `us-east-1b` (para satisfazer requisito de 2 AZs do `aws_db_subnet_group`)
    - Declarar `aws_internet_gateway` anexado à VPC
    - Declarar `aws_route_table` com rota `0.0.0.0/0 → IGW` e `aws_route_table_association` com a subnet pública
    - Declarar `aws_security_group` para EC2 (SG-EC2): ingresso TCP 80 de `0.0.0.0/0`, ingresso TCP 22 de `var.allowed_ssh_cidr`, egresso irrestrito
    - Declarar `aws_security_group` para RDS (SG-RDS): ingresso TCP 5432 somente do `SG-EC2` via `source_security_group_id` (NÃO usar `0.0.0.0/0`), egresso irrestrito
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 8.2_

  - [ ] 1.4 Criar `terraform/modules/networking/outputs.tf`
    - Exportar: `vpc_id`, `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id`, `security_group_rds_id`
    - _Requirements: 1.10, 5.2_

  - [ ]* 1.5 Verificar validação do módulo Networking
    - Executar `terraform init -backend=false && terraform validate` no diretório `terraform/`
    - O comando deve retornar `Success! The configuration is valid.`
    - _Requirements: 1.9_

- [ ] 2. Checkpoint — Validar Etapa 2
  - Garantir que `terraform validate` retorna zero erros para o módulo Networking.
  - Executar `terraform plan -target=module.networking` e verificar que o plan mostra exatamente 9 recursos a adicionar (`aws_vpc`, 3× `aws_subnet`, `aws_internet_gateway`, `aws_route_table`, `aws_route_table_association`, 2× `aws_security_group`).
  - Perguntar ao usuário se há dúvidas antes de prosseguir.

- [ ] 3. Etapa 3 — Módulo Database + Root Module
  - [ ] 3.1 Criar `terraform/modules/database/variables.tf`
    - Declarar variáveis: `vpc_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_id`, `db_name`, `db_username` (sensitive), `db_password` (sensitive), `db_identifier` (default `moodle-db`)
    - _Requirements: 4.1, 4.5_

  - [ ] 3.2 Criar `terraform/modules/database/main.tf`
    - Declarar `aws_db_subnet_group` com as duas subnets privadas (az1 e az2) — obrigatório para satisfazer o requisito de 2 AZs distintas
    - Declarar `aws_db_instance` com: `engine = "postgres"`, `engine_version = "15"`, `instance_class = "db.t3.micro"`, `allocated_storage = 20`, `storage_type = "gp2"`, `publicly_accessible = false`, `skip_final_snapshot = true`, `backup_retention_period = 1`
    - Anexar Security_Group_RDS via `vpc_security_group_ids`
    - Aceitar `db_name`, `db_username`, `db_password` via variáveis de input
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.7, 4.8, 8.3_

  - [ ] 3.3 Criar `terraform/modules/database/outputs.tf`
    - Exportar `db_address` (atributo `address` do `aws_db_instance`, sem porta)
    - _Requirements: 4.6_

  - [ ] 3.4 Criar `terraform/variables.tf` (Root Module)
    - Declarar: `aws_region` (default `"us-east-1"`), `public_key_material` (string, sem default), `db_username` (sensitive), `db_password` (sensitive), `db_name` (default `"moodle"`), `allowed_ssh_cidr` (string, sem default `0.0.0.0/0`)
    - Nenhuma variável sensível deve ter valor hardcoded
    - _Requirements: 5.3, 8.1, 8.2_

  - [ ] 3.5 Criar `terraform/main.tf` (Root Module — fase parcial: networking + database)
    - Chamar `module "networking"` passando `allowed_ssh_cidr = var.allowed_ssh_cidr`
    - Chamar `module "database"` passando: `vpc_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_id` do módulo networking; e `db_name`, `db_username`, `db_password` do Root Module
    - Bloco `provider "aws"` com `region = var.aws_region`
    - _Requirements: 5.1, 5.2_

  - [ ] 3.6 Criar `terraform/outputs.tf` (Root Module)
    - Exportar: `instance_public_dns` (virá do módulo compute na Etapa 4), `rds_endpoint` (de `module.database.db_address`), `vpc_id` (de `module.networking.vpc_id`)
    - Para `instance_public_dns`, usar valor placeholder que será preenchido na Etapa 4
    - _Requirements: 5.4_

  - [ ] 3.7 Criar `terraform/terraform.tfvars.example`
    - Incluir todas as variáveis do Root Module com valores fictícios/de exemplo
    - Documentar que `allowed_ssh_cidr` deve ser substituído pelo IP próprio (`x.x.x.x/32`) — NÃO usar `0.0.0.0/0`
    - Documentar que `db_password` deve ser substituído por uma senha real
    - _Requirements: 5.3, 8.2, 8.4_

  - [ ]* 3.8 Verificar validação do Root Module com networking + database
    - Executar `terraform validate` e confirmar zero erros
    - Executar `terraform plan` e verificar que o plan mostra 11 recursos (9 networking + 2 database) sem nenhum recurso de EC2
    - _Requirements: 4.9, 5.5_

- [ ] 4. Checkpoint — Validar Etapa 3
  - Garantir que `terraform validate` retorna zero erros.
  - O plan deve mostrar exatamente `Plan: 11 to add` (9 networking + `aws_db_subnet_group` + `aws_db_instance`).
  - Nenhum recurso de EC2 deve aparecer no plan ainda.
  - Perguntar ao usuário se há dúvidas antes de prosseguir.

- [ ] 5. Etapa 4 — Módulo Compute + user_data.sh
  - [ ] 5.1 Criar `terraform/modules/compute/variables.tf`
    - Declarar variáveis: `vpc_id`, `subnet_id`, `security_group_id`, `public_key_material` (sem default), `db_host`, `db_port` (default `"5432"`), `db_name`, `db_user`, `db_password` (sensitive), `instance_type` (default `"t3.medium"`)
    - _Requirements: 2.1, 2.5, 2.6_

  - [ ] 5.2 Criar `terraform/modules/compute/user_data.sh`
    - Adicionar `set -euo pipefail` na primeira linha do script
    - Instalar Docker Engine 24+ via `dnf install -y docker`
    - Habilitar e iniciar o serviço Docker: `systemctl enable --now docker`
    - Instalar Docker Compose v2 como plugin CLI: `mkdir -p /usr/local/lib/docker/cli-plugins && curl -SL <url-compose> -o .../docker-compose && chmod +x`
    - Criar diretório `/opt/moodle/` e gerar arquivo `/opt/moodle/.env` com as 5 variáveis de template: `${db_name}`, `${db_user}`, `${db_password}`, `${db_host}`, `${db_port}` (sintaxe templatefile do Terraform)
    - Copiar `docker-compose.yml` para `/opt/moodle/` e executar `docker compose -f /opt/moodle/docker-compose.yml up -d`
    - Redirecionar saída para `/var/log/user-data.log`; qualquer erro aborta via `set -euo pipefail`
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [ ] 5.3 Criar `terraform/modules/compute/main.tf`
    - Declarar `data "aws_ami" "amazon_linux_2023"` com `most_recent = true`, `owners = ["amazon"]`, filtro `name = "al2023-ami-*-x86_64"`, filtro `virtualization-type = "hvm"` — NÃO usar AMI ID hardcoded
    - Declarar `data "aws_iam_instance_profile" "lab_role"` com `name = "LabRole"` — NUNCA declarar `resource "aws_iam_role"` ou `resource "aws_iam_instance_profile"`
    - Declarar `aws_key_pair` aceitando `var.public_key_material`
    - Declarar `aws_instance` com: `instance_type = var.instance_type`, `ami = data.aws_ami.amazon_linux_2023.id`, `subnet_id = var.subnet_id`, `vpc_security_group_ids = [var.security_group_id]`, `iam_instance_profile = data.aws_iam_instance_profile.lab_role.name`, `user_data = templatefile("${path.module}/user_data.sh", { db_host = var.db_host, db_port = var.db_port, db_name = var.db_name, db_user = var.db_user, db_password = var.db_password })`
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

  - [ ] 5.4 Criar `terraform/modules/compute/outputs.tf`
    - Exportar `instance_public_dns` (atributo `public_dns` do `aws_instance`)
    - _Requirements: 2.7, 5.4_

  - [ ] 5.5 Atualizar `terraform/main.tf` para incluir o módulo compute
    - Adicionar chamada `module "compute"` passando: `subnet_id` e `security_group_id` do módulo networking; `db_host` do módulo database; `public_key_material`, `db_name`, `db_username`, `db_password` do Root Module
    - Atualizar `outputs.tf` para resolver `instance_public_dns = module.compute.instance_public_dns`
    - _Requirements: 5.2, 5.4_

  - [ ]* 5.6 Verificar validação completa e plan com todos os módulos
    - Executar `terraform validate` e confirmar zero erros e zero warnings
    - Executar `terraform plan` e verificar `Plan: 12 to add` (9 networking + 2 database + 1 EC2)
    - Confirmar que nenhum `resource "aws_iam_role"` ou `resource "aws_iam_instance_profile"` aparece no plan
    - _Requirements: 2.4, 2.8, 5.5, 5.6_

  - [ ]* 5.7 Escrever property test para user_data.sh sem placeholders residuais (Property 1)
    - **Property 1: templatefile renderiza todas as variáveis do user_data.sh sem placeholders residuais**
    - Implementar em `tests/test_user_data_no_unresolved_placeholders.py` usando `@given` do Hypothesis para gerar combinações de `db_host`, `db_port`, `db_name`, `db_user`, `db_password`
    - Verificar que `${` não aparece no script renderizado e que todos os valores estão presentes
    - Usar `@settings(max_examples=100)` e tag `# Feature: moodle-aws-terraform, Property 1`
    - **Validates: Requirements 2.6, 3.4**

  - [ ]* 5.8 Escrever property test para ausência de credenciais hardcoded (Property 2)
    - **Property 2: Nenhum arquivo Terraform ou shell contém credenciais em texto literal**
    - Implementar em `tests/test_no_hardcoded_credentials.py` usando `@given(filepath=st.sampled_from(...))` para amostrar todos os `.tf` e `.sh` em `terraform/`
    - Usar regex `(password|secret|aws_access_key_id|aws_secret_access_key)\s*=\s*"[^"${}][^"]*"` para detectar credenciais
    - Usar `@settings(max_examples=100)` e tag `# Feature: moodle-aws-terraform, Property 2`
    - **Validates: Requirements 5.3, 8.4**

- [ ] 6. Checkpoint — Validar Etapa 4
  - Garantir que `terraform validate` e `terraform plan` retornam zero erros com `Plan: 12 to add`.
  - Garantir que nenhum IAM resource é declarado (somente data sources).
  - Perguntar ao usuário se há dúvidas antes de prosseguir.

- [ ] 7. Etapa 5 — CI/CD + Documentação
  - [ ] 7.1 Implementar `.github/workflows/terraform-plan.yml`
    - Remover qualquer stub `if: false` ou step placeholder existente
    - Declarar `on: workflow_dispatch` como único trigger
    - Adicionar step `actions/checkout@v4`
    - Adicionar step `aws-actions/configure-aws-credentials@v4` lendo `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` dos GitHub Secrets
    - Adicionar step `hashicorp/setup-terraform@v3`
    - Adicionar step `terraform init` com `working-directory: terraform/`
    - Adicionar step `terraform plan` com `working-directory: terraform/` — deve falhar o job se qualquer step retornar código ≠ 0
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7_

  - [ ] 7.2 Criar `docs/architecture-design.md`
    - Incluir diagrama Mermaid com todos os nós obrigatórios: VPC, subnet pública, 2 subnets privadas, Internet Gateway, Route Table, EC2, RDS, SG-EC2, SG-RDS, Internet (externo)
    - Incluir todas as setas rotuladas e direcionais mostrando fluxo `Internet → IGW → EC2 → RDS`
    - Incluir seção "Componentes" descrevendo todos os 8 componentes principais
    - Incluir seção "Decisões de Design" com tabela onde cada linha (EC2, RDS, AMI, topologia de rede, IAM) contém justificativa completa sem TODO/TBD
    - Incluir seção "Custo Estimado" com tabela de custos (EC2, RDS, EBS, transferência de dados) e URL válida do AWS Pricing Calculator
    - Garantir que nenhuma linha corresponda ao padrão `<!--\s*TODO:`
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6_

  - [ ]* 7.3 Escrever property test para ausência de TODOs no documento de arquitetura (Property 3)
    - **Property 3: O documento de arquitetura não contém blocos TODO não preenchidos**
    - Implementar em `tests/test_architecture_no_todo.py` usando `@given(line=st.sampled_from(...))` para amostrar linhas do `docs/architecture-design.md`
    - Verificar que nenhuma linha corresponde a `<!--\s*TODO:`
    - Usar `@settings(max_examples=100)` e tag `# Feature: moodle-aws-terraform, Property 3`
    - **Validates: Requirements 7.6**

  - [ ]* 7.4 Escrever property test para nós obrigatórios do diagrama Mermaid (Property 4)
    - **Property 4: O documento de arquitetura contém todos os nós obrigatórios do diagrama Mermaid**
    - Implementar em `tests/test_mermaid_required_nodes.py` usando `@given(node=st.sampled_from(REQUIRED_NODES))` onde `REQUIRED_NODES = ["VPC", "EC2", "RDS", "Internet Gateway", "Route Table", "Subnet"]`
    - Verificar que cada nó aparece em pelo menos um bloco Mermaid do documento
    - Usar `@settings(max_examples=100)` e tag `# Feature: moodle-aws-terraform, Property 4`
    - **Validates: Requirements 7.2**

- [ ] 8. Checkpoint Final — Validar Etapa 5
  - Executar `grep -c "<!-- TODO:" docs/architecture-design.md` e confirmar que retorna `0`
  - Executar `pytest tests/ --tb=short` e confirmar que todos os property tests passam (se implementados)
  - Verificar que o workflow `.github/workflows/terraform-plan.yml` não contém `if: false`
  - Perguntar ao usuário se há dúvidas antes de considerar a implementação concluída.

## Notes

- Tasks marcadas com `*` são opcionais e podem ser puladas para um MVP mais rápido
- Cada task referencia os requisitos específicos para rastreabilidade
- **Restrição crítica:** NUNCA declarar `resource "aws_iam_role"` ou `resource "aws_iam_instance_profile"` — usar exclusivamente `data "aws_iam_instance_profile" { name = "LabRole" }`
- **Restrição crítica:** `aws_db_subnet_group` exige subnets em pelo menos 2 AZs distintas (`us-east-1a` e `us-east-1b`)
- **Restrição crítica:** `allowed_ssh_cidr` não deve ter default `0.0.0.0/0`; documentar no `tfvars.example` que o usuário deve usar seu IP (`x.x.x.x/32`)
- **Restrição crítica:** AMI via `data "aws_ami"` com filtros `owner=amazon` e `name=al2023-ami-*-x86_64` — nunca hardcoded
- Os property tests usam pytest + Hypothesis e rodam localmente sem credenciais AWS (`pytest tests/ --tb=short`)
- Credenciais do Learn Lab expiram em ~4h; renovar antes de `terraform apply` longo

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["1.3"] },
    { "id": 2, "tasks": ["1.4"] },
    { "id": 3, "tasks": ["1.5", "3.1", "3.4"] },
    { "id": 4, "tasks": ["3.2", "3.7"] },
    { "id": 5, "tasks": ["3.3", "3.5"] },
    { "id": 6, "tasks": ["3.6", "3.8"] },
    { "id": 7, "tasks": ["5.1", "5.2"] },
    { "id": 8, "tasks": ["5.3"] },
    { "id": 9, "tasks": ["5.4", "5.5"] },
    { "id": 10, "tasks": ["5.6", "5.7", "5.8"] },
    { "id": 11, "tasks": ["7.1", "7.2"] },
    { "id": 12, "tasks": ["7.3", "7.4"] }
  ]
}
```
