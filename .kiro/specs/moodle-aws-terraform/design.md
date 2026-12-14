# Design Document — Moodle AWS Terraform

## Overview

Este documento descreve o design técnico da infraestrutura AWS para o desafio Moodle Docker AWS. O objetivo é provisionar, via Terraform, toda a rede e os serviços de computação e banco de dados necessários para executar o Moodle 4.x na AWS, reaproveitando a imagem Docker já validada no ambiente local.

A infraestrutura é composta por três módulos Terraform (`networking`, `compute`, `database`) chamados por um Root Module. A instância EC2 recebe um `user_data.sh` que instala o Docker automaticamente no boot e sobe os contêineres Moodle+PostgreSQL com `docker compose up -d`. O banco de dados PostgreSQL 15 roda no RDS em subnet privada, sem acesso direto da internet.

Toda a solução opera dentro das restrições do **AWS Learn Lab**: sem criação de IAM roles/usuários, sem Route 53, ACM ou CloudFront. O LabRole pré-existente é referenciado via `data "aws_iam_instance_profile"`. O acesso ao Moodle é feito pelo DNS público da EC2 na porta 80 (HTTP).

A implementação segue um **plano de 5 etapas incrementais**, onde cada etapa tem um critério de teste verificável antes de avançar para a próxima. Essa abordagem garante que o aluno acumule pontos gradualmente e identifique problemas de forma isolada.

---

## Architecture

### Diagrama de Componentes AWS

```mermaid
graph TD
    INTERNET["🌐 Internet"]

    subgraph AWS_REGION["Região: us-east-1"]
        subgraph VPC["VPC — 10.0.0.0/16\nenable_dns_hostnames = true"]
            IGW["Internet Gateway"]
            RT["Route Table Pública\n0.0.0.0/0 → IGW"]

            subgraph PUBLIC["Subnet Pública — 10.0.1.0/24 (us-east-1a)\nmap_public_ip_on_launch = true"]
                SG_EC2["SG-EC2\nTCP 80 ← 0.0.0.0/0\nTCP 22 ← allowed_ssh_cidr\nEgresso: *"]
                EC2["EC2 t3.medium\nAmazon Linux 2023\nDocker 24+ + Compose v2\nMoodle 4.x :80"]
            end

            subgraph PRIV_A["Subnet Privada A — 10.0.2.0/24 (us-east-1a)"]
                RDS["RDS PostgreSQL 15\ndb.t3.micro · 20 GB gp2\npublicly_accessible = false"]
                SG_RDS["SG-RDS\nTCP 5432 ← SG-EC2\nEgresso: *"]
            end

            subgraph PRIV_B["Subnet Privada B — 10.0.3.0/24 (us-east-1b)"]
                SUBNET_B["aws_db_subnet_group\n(2 AZs obrigatórias)"]
            end
        end

        LABROLE["LabRole\ndata aws_iam_instance_profile"]
    end

    INTERNET -->|"HTTP :80"| IGW
    IGW --> RT
    RT --> EC2
    EC2 -->|"TCP :5432 (VPC privada)"| RDS
    RDS -.->|"subnet group"| SUBNET_B
    EC2 -.->|"instance profile"| LABROLE
```

### Diagrama de Fluxo de Dados (Requisição HTTP)

```mermaid
sequenceDiagram
    participant Browser as Navegador (Internet)
    participant IGW as Internet Gateway
    participant EC2 as EC2 (Docker · Moodle)
    participant RDS as RDS PostgreSQL 15

    Browser->>IGW: HTTP GET :80 (DNS público EC2)
    IGW->>EC2: Encaminha via Route Table pública
    Note over EC2: Contêiner Moodle recebe a request
    EC2->>RDS: Query SQL · TCP :5432 (subnet privada)
    RDS-->>EC2: ResultSet
    EC2-->>Browser: HTTP 200 + HTML Moodle
```

O RDS nunca recebe tráfego direto da internet. A porta 5432 só aceita conexões originárias do Security Group da EC2, dentro da VPC.

---

## Components and Interfaces

### Tabela de Módulos Terraform

| Módulo | Caminho | Responsabilidade | Recursos declarados |
|---|---|---|---|
| **networking** | `terraform/modules/networking/` | Rede base da VPC | `aws_vpc`, 3× `aws_subnet`, `aws_internet_gateway`, `aws_route_table`, `aws_route_table_association`, 2× `aws_security_group` |
| **compute** | `terraform/modules/compute/` | Instância EC2 + chave SSH | `data aws_ami`, `data aws_iam_instance_profile`, `aws_key_pair`, `aws_instance` |
| **database** | `terraform/modules/database/` | Banco de dados gerenciado | `aws_db_subnet_group`, `aws_db_instance` |
| **root** | `terraform/` | Orquestração dos módulos | Chama os 3 módulos, expõe outputs finais |

### Interfaces entre Módulos (outputs → inputs)

```
networking.vpc_id               → compute.vpc_id
networking.public_subnet_id     → compute.subnet_id
networking.security_group_ec2_id → compute.security_group_id

networking.vpc_id               → database.vpc_id
networking.private_subnet_az1_id → database.private_subnet_az1_id
networking.private_subnet_az2_id → database.private_subnet_az2_id
networking.security_group_rds_id → database.security_group_id

database.db_address             → compute.db_host (via Root Module)
```

### Variáveis do Root Module

| Variável | Tipo | Sensível | Descrição |
|---|---|---|---|
| `aws_region` | `string` | não | Região AWS (padrão: `us-east-1`) |
| `public_key_material` | `string` | não | Conteúdo da chave pública SSH para o `aws_key_pair` |
| `db_username` | `string` | sim | Usuário do banco de dados RDS |
| `db_password` | `string` | sim | Senha do banco de dados RDS |
| `db_name` | `string` | não | Nome do banco de dados |
| `allowed_ssh_cidr` | `string` | não | CIDR autorizado para SSH na EC2 (não deve ser `0.0.0.0/0`) |

### Outputs do Root Module

| Output | Valor | Uso |
|---|---|---|
| `instance_public_dns` | DNS público da EC2 | URL de acesso ao Moodle: `http://<dns>` |
| `rds_endpoint` | Endpoint do RDS | Diagnóstico / conexão manual |
| `vpc_id` | ID da VPC | Referência para recursos futuros |

---

## Data Models

### Topologia de Rede

| Recurso | CIDR / Tipo | AZ | Roteamento |
|---|---|---|---|
| VPC | `10.0.0.0/16` | — | `enable_dns_hostnames = true` |
| Subnet pública | `10.0.1.0/24` | `us-east-1a` | Route Table → IGW |
| Subnet privada A | `10.0.2.0/24` | `us-east-1a` | Sem rota para IGW |
| Subnet privada B | `10.0.3.0/24` | `us-east-1b` | Sem rota para IGW |

### Especificação da EC2

| Atributo | Valor |
|---|---|
| Tipo | `t3.medium` (2 vCPU, 4 GB RAM) |
| AMI | Amazon Linux 2023 (última, via `data "aws_ami"`) |
| Subnet | Pública (`10.0.1.0/24`) |
| Security Group | SG-EC2 |
| IAM Instance Profile | `LabRole` (via `data "aws_iam_instance_profile"`) |
| User Data | `templatefile("user_data.sh", { db_host, db_port, db_name, db_user, db_password })` |

### Especificação do RDS

| Atributo | Valor |
|---|---|
| Engine | `postgres` versão `15` |
| Classe | `db.t3.micro` |
| Armazenamento | `20` GB, tipo `gp2` |
| `publicly_accessible` | `false` |
| `skip_final_snapshot` | `true` |
| `backup_retention_period` | `1` dia |
| Subnet Group | Subnets privadas A (`us-east-1a`) e B (`us-east-1b`) |
| Security Group | SG-RDS |

### Regras de Security Group

**SG-EC2**
| Direção | Protocolo | Porta | Origem |
|---|---|---|---|
| Ingresso | TCP | 80 | `0.0.0.0/0` |
| Ingresso | TCP | 22 | `var.allowed_ssh_cidr` |
| Egresso | Todos | Todos | `0.0.0.0/0` |

**SG-RDS**
| Direção | Protocolo | Porta | Origem |
|---|---|---|---|
| Ingresso | TCP | 5432 | `security_group_id` do SG-EC2 |
| Egresso | Todos | Todos | `0.0.0.0/0` |

### AMI Data Source

```hcl
data "aws_ami" "amazon_linux_2023" {
  most_recent = true
  owners      = ["amazon"]
  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }
  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}
```

### user_data.sh — Fluxo de Execução

```
1. set -euo pipefail
2. dnf install -y docker
3. systemctl enable --now docker
4. mkdir -p /usr/local/lib/docker/cli-plugins
5. curl -SL docker-compose binary → /usr/local/lib/docker/cli-plugins/docker-compose
6. chmod +x docker-compose
7. mkdir -p /opt/moodle
8. Gerar /opt/moodle/.env com variáveis injetadas pelo templatefile():
      POSTGRES_DB=${db_name}
      POSTGRES_USER=${db_user}
      POSTGRES_PASSWORD=${db_password}
      MOODLE_DATABASE_HOST=${db_host}
      MOODLE_DATABASE_PORT_NUMBER=${db_port}
      MOODLE_DATABASE_TYPE=pgsql
9. Copiar docker-compose.yml para /opt/moodle/
10. docker compose -f /opt/moodle/docker-compose.yml up -d
```

> Qualquer step que retorne código de saída ≠ 0 aborta o script e grava em `/var/log/user-data.log` (garantido por `set -euo pipefail`).

---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

A análise do prework identificou que a maioria dos requisitos desta feature são verificações de configuração IaC (SMOKE) ou integração em infraestrutura real (INTEGRATION), categorias para as quais property-based testing não é adequado. Os requisitos com lógica que varia com a entrada são:

- Requisito 1.7: a regra SSH usa o valor exato de `allowed_ssh_cidr`
- Requisito 2.6 / 3.4: o `templatefile()` resolve todas as 5 variáveis sem placeholders residuais
- Requisito 5.3 / 8.4: nenhum arquivo `.tf` ou `.sh` contém credenciais em texto literal
- Requisito 7.2 / 7.6: o documento de arquitetura contém todos os nós obrigatórios e nenhum `<!-- TODO: -->`

### Property 1: templatefile renderiza todas as variáveis do user_data.sh sem placeholders residuais

*Para qualquer* conjunto válido de valores `{db_host, db_port, db_name, db_user, db_password}`, o script `user_data.sh` renderizado pelo `templatefile()` deve conter cada um dos cinco valores literais exatos no .env gerado e não deve conter nenhum padrão `${...}` não resolvido.

**Validates: Requirements 2.6, 3.4**

### Property 2: Nenhum arquivo Terraform ou shell contém credenciais em texto literal

*Para qualquer* arquivo com extensão `.tf`, `.tfvars` ou `.sh` no diretório `terraform/`, o conteúdo do arquivo não deve corresponder a padrões de credencial conhecidos: strings que contenham `password =`, `secret =`, `aws_access_key_id =`, ou `aws_secret_access_key =` seguidos de um valor literal não vazio entre aspas.

**Validates: Requirements 5.3, 8.4**

### Property 3: O documento de arquitetura não contém blocos TODO não preenchidos

*Para qualquer* linha do arquivo `docs/architecture-design.md`, ela não deve corresponder ao padrão regex `<!--\s*TODO:`.

**Validates: Requirements 7.6**

### Property 4: O documento de arquitetura contém todos os nós obrigatórios do diagrama Mermaid

*Para qualquer* subconjunto dos nós obrigatórios {VPC, subnet pública, subnet privada, Internet Gateway, Route Table, EC2, RDS, Security Group EC2, Security Group RDS}, cada nó deve ter uma representação (label ou string identificadora) dentro do bloco Mermaid do arquivo `docs/architecture-design.md`.

**Validates: Requirements 7.2**

---

## Error Handling

### Falhas no user_data.sh

| Cenário | Comportamento esperado |
|---|---|
| `dnf install docker` retorna ≠ 0 | `set -euo pipefail` aborta; erro gravado em `/var/log/user-data.log` pelo systemd |
| `curl` para baixar Docker Compose falha | Script aborta; nenhum contêiner é iniciado |
| `docker compose up -d` retorna ≠ 0 | Script aborta; `/var/log/user-data.log` registra o erro e os logs do contêiner com `docker compose logs` |
| RDS ainda não disponível no boot | O healthcheck do `db` no `docker-compose.yml` fica em retry; o Moodle aguarda com `depends_on: service_healthy` |

### Falhas no health-check.sh

O script já implementa retry (3 tentativas com 30s de intervalo). Se todas falharem, exibe diagnóstico direcionado (`FAILED_CHECK` = raiz | login | conteudo) e retorna exit code 1.

### Erros comuns do Terraform no Learn Lab

| Erro | Causa | Solução |
|---|---|---|
| `AccessDenied: iam:CreateRole` | Uso de `resource "aws_iam_role"` | Trocar por `data "aws_iam_instance_profile"` para `LabRole` |
| `ExpiredTokenException` | Credenciais expiradas (~4h) | Renovar no portal AWS Academy e atualizar `~/.aws/credentials` |
| `InvalidSubnet: RDS needs ≥ 2 AZs` | Subnet group com apenas 1 subnet | Criar `private_subnet_az2` em `us-east-1b` |
| `terraform validate` falha em módulo | Referência a output inexistente | Verificar nomes em `outputs.tf` do módulo chamado |

---

## Testing Strategy

### Abordagem Dual: Testes Estáticos + Integração

A suite de testes do repositório usa **pytest + Hypothesis** para validar propriedades estruturais do repositório sem precisar de credenciais AWS. Os testes de integração real exigem `terraform apply` com credenciais ativas.

### Testes Estáticos (já existem ou devem ser adicionados)

| Arquivo de teste | Cobertura | Tipo |
|---|---|---|
| `test_terraform_module_structure.py` | Cada módulo tem `main.tf`, `variables.tf`, `outputs.tf` | Property (Hypothesis) |
| `test_compose_no_hardcoded_creds.py` | `docker-compose.yml` sem credenciais em texto | Property (Hypothesis) |
| `test_docs_exist.py` | `docs/architecture-design.md` existe | Smoke |
| `test_architecture_template_sections.py` | Seções obrigatórias presentes no doc | Property (Hypothesis) |
| `test_gitignore_patterns.py` | `.gitignore` cobre `.env`, `*.tfvars`, `*.pem` | Property (Hypothesis) |
| `test_workflow_step_comments.py` | Workflows não têm stubs / `if: false` | Smoke |

### Property-Based Tests a implementar (alinhados com as Correctness Properties)

**Property 1 — templatefile sem placeholders residuais**
```python
# Feature: moodle-aws-terraform, Property 1: templatefile renders all user_data.sh variables
@given(
    db_host=st.text(min_size=1, alphabet=st.characters(whitelist_categories=("L", "N", "P"))),
    db_port=st.integers(min_value=1024, max_value=65535).map(str),
    db_name=st.text(min_size=1, max_size=32),
    db_user=st.text(min_size=1, max_size=32),
    db_password=st.text(min_size=8, max_size=64),
)
@settings(max_examples=100)
def test_user_data_no_unresolved_placeholders(db_host, db_port, db_name, db_user, db_password):
    template = Path("terraform/modules/compute/user_data.sh").read_text()
    rendered = template.replace("${db_host}", db_host) \
                       .replace("${db_port}", db_port) \
                       .replace("${db_name}", db_name) \
                       .replace("${db_user}", db_user) \
                       .replace("${db_password}", db_password)
    assert "${" not in rendered
    for value in [db_host, db_port, db_name, db_user, db_password]:
        assert value in rendered
```

**Property 2 — sem credenciais hardcoded**
```python
# Feature: moodle-aws-terraform, Property 2: no hardcoded credentials in terraform files
@given(filepath=st.sampled_from(list(Path("terraform").rglob("*.tf")) + list(Path("terraform").rglob("*.sh"))))
@settings(max_examples=100)
def test_no_hardcoded_credentials(filepath):
    content = filepath.read_text()
    forbidden = re.compile(r'(password|secret|aws_access_key_id|aws_secret_access_key)\s*=\s*"[^"${}][^"]*"', re.I)
    assert not forbidden.search(content), f"Possible hardcoded credential in {filepath}"
```

**Property 3 — sem TODO no architecture-design.md**
```python
# Feature: moodle-aws-terraform, Property 3: architecture document has no TODO blocks
@given(line=st.sampled_from(Path("docs/architecture-design.md").read_text().splitlines()))
@settings(max_examples=100)
def test_architecture_doc_no_todo(line):
    assert not re.search(r'<!--\s*TODO:', line)
```

**Property 4 — diagrama Mermaid contém todos os nós obrigatórios**
```python
# Feature: moodle-aws-terraform, Property 4: Mermaid diagram contains all required nodes
REQUIRED_NODES = ["VPC", "EC2", "RDS", "Internet Gateway", "Route Table", "Subnet"]

@given(node=st.sampled_from(REQUIRED_NODES))
@settings(max_examples=100)
def test_mermaid_contains_required_nodes(node):
    content = Path("docs/architecture-design.md").read_text()
    mermaid_blocks = re.findall(r"```mermaid(.*?)```", content, re.DOTALL)
    assert any(node in block for block in mermaid_blocks), f"Required node '{node}' not found in any Mermaid block"
```

### Testes de Integração (requerem `terraform apply`)

| Critério | Comando de verificação |
|---|---|
| Docker instalado na EC2 | `ssh ec2-user@<DNS> docker --version` |
| Docker Compose v2 instalado | `ssh ec2-user@<DNS> docker compose version` |
| Contêineres rodando | `ssh ec2-user@<DNS> docker ps` |
| Moodle acessível | `./scripts/health-check.sh http://<DNS>` |
| Logs de boot | `ssh ec2-user@<DNS> sudo cat /var/log/cloud-init-output.log` |

### Configuração dos Testes de Propriedade

- Mínimo de **100 iterações** por property test (`@settings(max_examples=100)`)
- Tag de rastreabilidade em cada teste: `# Feature: moodle-aws-terraform, Property N: <descrição>`
- Executar com: `pytest tests/ --tb=short` (ambiente local, sem credenciais AWS)

---

## Plano de Implementação em Etapas Incrementais

Este plano estrutura a implementação em 5 etapas ordenadas, cada uma com um critério de aceitação verificável antes de avançar.

### Etapa 1 — Validar Docker Local (20 pts garantidos)

**Objetivo:** Confirmar que o ambiente Docker já funciona e coletar pontuação base.

**Ações:**
1. `cp docker/.env.example docker/.env` e ajustar senhas
2. `docker compose -f docker/docker-compose.yml up -d`
3. Aguardar ~2 min (healthcheck do PostgreSQL)

**Critério de aceitação:**
```bash
./scripts/health-check.sh http://localhost:8080
# Deve exibir [✓] Moodle está respondendo e retornar exit code 0
```

**Por que testar aqui?** Garante que a imagem Docker base está correta antes de qualquer trabalho na AWS.

---

### Etapa 2 — Módulo Networking (base da infraestrutura)

**Objetivo:** Criar a estrutura de rede AWS sem ainda provisionar compute ou banco de dados.

**Arquivos a criar:**
- `terraform/versions.tf`
- `terraform/modules/networking/main.tf`
- `terraform/modules/networking/variables.tf`
- `terraform/modules/networking/outputs.tf`

**Critério de aceitação:**
```bash
cd terraform
terraform init -backend=false
terraform validate   # deve retornar: Success! The configuration is valid.
terraform plan -target=module.networking  # deve mostrar: Plan: 8 to add
```

**Recursos esperados no plan:** `aws_vpc` (1), `aws_subnet` (3), `aws_internet_gateway` (1), `aws_route_table` (1), `aws_route_table_association` (1), `aws_security_group` (2) = **9 recursos**.

---

### Etapa 3 — Módulo Database + Root Module parcial

**Objetivo:** Adicionar a camada de banco de dados e o Root Module que chama networking + database.

**Arquivos a criar:**
- `terraform/modules/database/main.tf`
- `terraform/modules/database/variables.tf`
- `terraform/modules/database/outputs.tf`
- `terraform/main.tf` (chamando apenas networking e database)
- `terraform/variables.tf`
- `terraform/outputs.tf`
- `terraform/terraform.tfvars.example`

**Critério de aceitação:**
```bash
terraform validate   # zero erros
terraform plan       # deve mostrar networking (9) + database (2) = Plan: 11 to add
                     # sem nenhum recurso de EC2 ainda
```

**Por que antes do compute?** O RDS demora ~5 min para provisionar. Validar sua configuração de forma isolada reduz ciclos de debug.

---

### Etapa 4 — Módulo Compute + user_data.sh

**Objetivo:** Adicionar a EC2 com script de boot e completar o Root Module.

**Arquivos a criar:**
- `terraform/modules/compute/main.tf`
- `terraform/modules/compute/variables.tf`
- `terraform/modules/compute/outputs.tf`
- `terraform/modules/compute/user_data.sh`
- Atualizar `terraform/main.tf` para incluir o módulo compute

**Critério de aceitação (pré-apply):**
```bash
terraform validate   # zero erros
terraform plan       # Plan: 12 to add, 0 to change, 0 to destroy
                     # (9 networking + 2 database + 1 EC2 = 12 recursos)
```

**Critério de aceitação (pós-apply):**
```bash
terraform apply -auto-approve
# Aguardar ~8 min para boot da EC2 + setup Moodle
./scripts/health-check.sh http://$(terraform output -raw instance_public_dns)
# Deve retornar exit code 0
```

---

### Etapa 5 — CI/CD + Documentação (15 + 20 pts)

**Objetivo:** Implementar o workflow `terraform-plan.yml` e preencher o documento de arquitetura.

**Ações:**
1. Implementar `.github/workflows/terraform-plan.yml` (remover stub `if: false`)
2. Configurar secrets no GitHub: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`
3. Preencher `docs/architecture-design.md` a partir do template

**Critério de aceitação CI:**
```
GitHub Actions → terraform-plan.yml → Run workflow
# Job deve terminar com status ✅ (verde)
# Step "Terraform Plan" deve mostrar Plan: N to add sem erros
```

**Critério de aceitação documentação:**
```bash
grep -c "<!-- TODO:" docs/architecture-design.md
# Deve retornar 0 (nenhum TODO restante)
pytest tests/test_architecture_template_sections.py -v
# Todos os testes devem passar
```

---

## Security Considerations

### Isolamento de rede
- O RDS está em duas subnets privadas sem rota para o IGW. O único caminho de entrada para a porta 5432 é via `source_security_group_id` do SG-EC2.
- A EC2 tem IP público apenas porque o Learn Lab não oferece NAT Gateway nem load balancer; em produção, a EC2 ficaria atrás de um ALB e usaria uma subnet privada.

### Gerenciamento de credenciais
- Variáveis `db_password` e `db_username` declaradas com `sensitive = true` — Terraform suprime os valores no output de `plan` e `apply`.
- O `terraform.tfvars` real **nunca** é versionado. O `.gitignore` já cobre `*.tfvars`; o repositório inclui apenas `terraform.tfvars.example` com valores fictícios.
- Credenciais do Learn Lab (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`) são armazenadas exclusivamente em GitHub Secrets — nunca em variáveis de ambiente commitadas.

### SSH
- A variável `allowed_ssh_cidr` não tem default igual a `0.0.0.0/0`. O `terraform.tfvars.example` documenta que o aluno deve substituir pelo próprio IP (`x.x.x.x/32`).
- Em produção, o SSH seria substituído por AWS Systems Manager Session Manager, eliminando a porta 22 completamente.

### Restrições do AWS Learn Lab
- **Nunca** declarar `resource "aws_iam_role"`, `resource "aws_iam_user"` ou `resource "aws_iam_instance_profile"` — resultará em `AccessDenied` no `terraform apply`.
- O LabRole (`data "aws_iam_instance_profile" "lab_role" { name = "LabRole" }`) fornece as permissões necessárias para a EC2.

### Rotação de credenciais
As credenciais do Learn Lab expiram em ~4h. Antes de um `terraform apply` longo, verificar o tempo restante no portal AWS Academy e renovar se houver menos de 1h disponível.

---

## Resumo para Estudo — Conceitos DevOps/AWS cobertos

| Conceito | Onde aparece neste projeto |
|---|---|
| **VPC e subnets** | `aws_vpc`, `aws_subnet` público/privado, CIDR planning |
| **Internet Gateway e Route Tables** | Roteamento 0.0.0.0/0 → IGW para subnet pública |
| **Security Groups** | Regras stateful; princípio do menor privilégio; referência entre SGs |
| **EC2 e AMI** | `data "aws_ami"` com filtros; tipo `t3.medium`; instance profile |
| **user_data / cloud-init** | Script de boot automático; `templatefile()` para injeção de variáveis |
| **RDS gerenciado** | `aws_db_subnet_group`; `aws_db_instance`; `publicly_accessible = false` |
| **Terraform modules** | Separação de responsabilidades; outputs/inputs entre módulos |
| **Terraform templatefile()** | Renderização de scripts com variáveis em tempo de plan |
| **GitHub Actions CI/CD** | `workflow_dispatch`; `aws-actions/configure-aws-credentials`; `hashicorp/setup-terraform` |
| **IAM no Learn Lab** | Restrições; uso de `data source` em vez de `resource` para o LabRole |
| **Property-based testing** | Hypothesis para validar estrutura do repositório sem credenciais |
| **Docker Compose em produção** | `healthcheck`; `depends_on: service_healthy`; volumes nomeados |
