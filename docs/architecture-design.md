# Design de Arquitetura

**Aluno:** Matheus Mantovani | **RA:** 1120245

---

## Visão Geral

Esta solução provisiona na AWS a infraestrutura para hospedar o Moodle 4.1 no AWS Academy Learner Lab. Toda a infraestrutura é declarada em Terraform, em três módulos com responsabilidades separadas: `networking` (rede e firewall), `compute` (EC2) e `database` (RDS).

O Moodle roda em uma instância EC2 `t3.micro` em uma subnet pública. No primeiro boot, o `user_data.sh` instala o Docker, clona este repositório e **constrói a imagem a partir do `docker/Dockerfile` do projeto**, o mesmo usado no ambiente local. Depois sobe o contêiner com os dados de conexão do RDS e instala o schema do Moodle pela linha de comando. O banco PostgreSQL 15 roda no RDS (`db.t3.micro`), em subnets privadas, sem acesso público.

As decisões seguem as restrições do Learner Lab: não é possível criar IAM roles (usa-se o `LabInstanceProfile` existente), os créditos são limitados (instâncias pequenas e sem NAT Gateway) e as credenciais são temporárias.

O workflow `terraform-plan.yml` roda `init`, `fmt -check`, `validate` e `plan` em todo Pull Request que altera `terraform/`, e publica a saída do plan como comentário no PR.

---

## Diagrama de Arquitetura

```
                         Internet
                            │  HTTP 80 (0.0.0.0/0)  /  SSH 22 (IP do admin /32)
                            ▼
┌───────────────────────── AWS us-east-1 ──────────────────────────────────────┐
│                     ┌──────────────────┐                                     │
│                     │ Internet Gateway │                                     │
│                     └────────┬─────────┘                                     │
│ ┌──────────────────── VPC 10.0.0.0/16 ┼─────────────────────────────────────┐│
│ │                Route Table pública: 0.0.0.0/0 → IGW                      ││
│ │                    ┌────────────────┴────────────────┐                   ││
│ │   AZ us-east-1a    │                                 │   AZ us-east-1b   ││
│ │ ┌──────────────────▼─────────────┐  ┌────────────────▼─────────────────┐ ││
│ │ │ Subnet pública 10.0.1.0/24     │  │ Subnet pública 10.0.4.0/24       │ ││
│ │ │ ┌────────────────────────────┐ │  │ (reservada para ALB/ASG futuros) │ ││
│ │ │ │ EC2 t3.micro · AL2023      │ │  └──────────────────────────────────┘ ││
│ │ │ │ SG: sg-app (80, 22)        │ │                                       ││
│ │ │ │ LabInstanceProfile         │ │                                       ││
│ │ │ │ Docker: build do           │ │                                       ││
│ │ │ │ docker/Dockerfile → Moodle │ │                                       ││
│ │ │ └─────────────┬──────────────┘ │                                       ││
│ │ └───────────────┼────────────────┘                                       ││
│ │                 │ PostgreSQL 5432 (SSL)                                  ││
│ │ ┌───────────────▼────────────────┐  ┌──────────────────────────────────┐ ││
│ │ │ Subnet privada 10.0.2.0/24     │  │ Subnet privada 10.0.3.0/24       │ ││
│ │ │ ┌────────────────────────────┐ │  │                                  │ ││
│ │ │ │ RDS PostgreSQL 15          │ │  │  (2ª AZ do DB Subnet Group)      │ ││
│ │ │ │ db.t3.micro · 20 GB gp2    │ │  │                                  │ ││
│ │ │ │ criptografado em repouso   │ │  │                                  │ ││
│ │ │ │ SG: sg-db (5432 só sg-app) │ │  │                                  │ ││
│ │ │ │ publicly_accessible=false  │ │  │                                  │ ││
│ │ │ └────────────────────────────┘ │  │                                  │ ││
│ │ └────────────────────────────────┘  └──────────────────────────────────┘ ││
│ │          Subnets privadas: sem rota para a internet                      ││
│ └──────────────────────────────────────────────────────────────────────────┘│
└──────────────────────────────────────────────────────────────────────────────┘

Fluxo de uma requisição:
  Usuário → Internet → IGW → Route Table pública → sg-app (libera 80) → EC2/Moodle
  EC2/Moodle → sg-db (libera 5432 só vindo de sg-app) → RDS PostgreSQL (subnet privada)
```

---

## Decisões de Design

| Componente | Escolha | Justificativa |
|---|---|---|
| Tipo de instância EC2 | `t3.micro` | Exigido pelo enunciado e o mais barato (2 vCPU, 1 GB). Como 1 GB é pouco para compilar as extensões PHP do Dockerfile e rodar o instalador do Moodle, o `user_data.sh` cria 2 GB de swap. |
| Imagem do Moodle | Build do `docker/Dockerfile` do projeto na EC2 | O mesmo Dockerfile do ambiente local roda na nuvem, sem depender de imagem de terceiros. A EC2 clona o repositório (`repo_url`/`repo_ref`) e faz `docker build`. |
| Engine do banco | RDS PostgreSQL 15 | Mesma versão do ambiente local (`postgres:15`). É um banco gerenciado: backups, patches e disponibilidade ficam com a AWS. |
| Classe do RDS | `db.t3.micro` | Exigido pelo enunciado e de menor custo (~US$ 13/mês). Suficiente para poucos usuários. |
| AMI da EC2 | Amazon Linux 2023 via `data "aws_ami"` | AMI oficial com Docker no `dnf`. O filtro `al2023-ami-*-x86_64` pega sempre a versão mais recente, sem ID fixo. |
| Topologia de rede | 2 subnets públicas + 2 privadas, em 2 AZs | O enunciado exige 2 públicas e 2 privadas em AZs diferentes. O DB Subnet Group exige 2 AZs. A 2ª subnet pública prepara a evolução para ALB, que também exige 2 AZs. |
| AZs | `data "aws_availability_zones"` | Evita AZ fixa no código. |
| Nomes dos SGs | Recursos `sg_app`/`sg_db`, tags `Name` `sg-app`/`sg-db`, nomes `moodle-sg-app`/`moodle-sg-db` | A AWS proíbe nomes de Security Group que começam com `sg-` (prefixo reservado aos IDs). A tag `Name` mostra `sg-app`/`sg-db` no console. |
| Sem NAT Gateway | Nenhum | Custa ~US$ 32/mês. O RDS não precisa de saída para a internet e a EC2 já está em subnet pública. |
| Acesso IAM | `LabInstanceProfile` via data source | O Learner Lab proíbe criar IAM. O `data` só lê o perfil existente. |
| Saídas entre módulos | `networking` → `database`/`compute`; `database` → `compute` | O `compute` recebe host, porta, nome, usuário e senha do banco pelos outputs do `database`. |

---

## Componentes

### VPC

VPC `moodle-vpc`, CIDR `10.0.0.0/16`, região `us-east-1`. `enable_dns_hostnames` e `enable_dns_support` habilitados, para a EC2 resolver o endpoint do RDS por nome.

### Subnets

| Recurso Terraform | Tipo | CIDR | AZ | Uso |
|---|---|---|---|---|
| `aws_subnet.public` | Pública | `10.0.1.0/24` | `names[0]` (us-east-1a) | EC2 do Moodle |
| `aws_subnet.public_az2` | Pública | `10.0.4.0/24` | `names[1]` (us-east-1b) | Reservada para ALB/Auto Scaling |
| `aws_subnet.private_az1` | Privada | `10.0.2.0/24` | `names[0]` (us-east-1a) | RDS |
| `aws_subnet.private_az2` | Privada | `10.0.3.0/24` | `names[1]` (us-east-1b) | 2ª AZ do DB Subnet Group |

As subnets públicas têm `map_public_ip_on_launch = true`, então a EC2 recebe IP público sem Elastic IP.

### Internet Gateway e Route Table

O Internet Gateway `moodle-igw` liga a VPC à internet. A Route Table `moodle-rt-public` tem a rota `0.0.0.0/0 → IGW` e está associada às duas subnets públicas. As subnets privadas usam a route table principal da VPC, que só tem a rota local. Por isso o RDS não tem caminho para a internet.

### Security Group `sg-app` (EC2)

**Ingresso:**
- `80/tcp` de `0.0.0.0/0`: acesso HTTP ao Moodle.
- `22/tcp` de `var.allowed_ssh_cidr`: SSH só do IP do administrador (`x.x.x.x/32`). A variável não tem valor padrão.

**Egresso:** tudo para `0.0.0.0/0`, para instalar pacotes, clonar o repositório e baixar as imagens base.

### Security Group `sg-db` (RDS)

**Ingresso:** `5432/tcp` somente com origem no `sg-app` (referência por Security Group, sem `cidr_blocks`).

**Egresso:** tudo para `0.0.0.0/0`.

Isso aplica o menor privilégio: nem outros recursos da própria VPC conseguem conectar no banco, só o que estiver no `sg-app`.

### Instância EC2

- **Tipo:** `t3.micro` (2 vCPU, 1 GB RAM) + 2 GB de swap criados no boot.
- **AMI:** Amazon Linux 2023, via `data "aws_ami"`.
- **Subnet:** pública `10.0.1.0/24`.
- **IAM:** `LabInstanceProfile` (data source).
- **Disco:** 30 GB gp3.
- **`user_data.sh`:**
  1. cria o swap;
  2. instala Docker, Git e Docker Compose v2 (`v2.29.7`, versão fixa);
  3. clona o repositório e roda `docker build` no `docker/Dockerfile`;
  4. gera o `.env` com os outputs do módulo `database` e `PGSSLMODE=require` (o RDS PostgreSQL 15 exige SSL);
  5. sobe o contêiner com `docker compose up -d`;
  6. instala o schema do Moodle com `admin/cli/install_database.php`.
- **`user_data_replace_on_change = true`:** mudar o script recria a EC2, porque o `user_data` só roda no primeiro boot.
- **Outputs:** `public_ip`, `public_dns`, `instance_id`.

### RDS PostgreSQL

- **Engine:** PostgreSQL 15, classe `db.t3.micro`.
- **Armazenamento:** 20 GB gp2, criptografado em repouso (`storage_encrypted = true`).
- **Multi-AZ:** desabilitado (custo).
- **Acesso público:** `publicly_accessible = false`.
- **DB Subnet Group:** as duas subnets privadas (2 AZs).
- **Backup:** retenção de 1 dia. `skip_final_snapshot = true` para o `terraform destroy` não travar.
- **Outputs:** `db_address`, `db_port`, `db_name`, `db_username` (sensível), `db_password` (sensível).

---

## Segurança

**Isolamento de rede:** o RDS fica em subnets privadas sem rota para a internet e com `publicly_accessible = false`. Mesmo com a senha vazada, o banco não é alcançável de fora da VPC.

**Menor privilégio nos Security Groups:** o `sg-db` aceita 5432 só do `sg-app`. O SSH no `sg-app` aceita só o IP do administrador.

**Credenciais protegidas:**
- As senhas são variáveis do Terraform com `sensitive = true` e sem valor padrão. Elas não aparecem no `plan`, no `apply` nem nos logs do Actions.
- Os valores reais ficam no `terraform.tfvars` local, que está no `.gitignore`. O repositório tem só o `terraform.tfvars.example`.
- No CI, as senhas chegam por GitHub Secrets (`TF_VAR_*`), e as credenciais AWS por `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` e `AWS_SESSION_TOKEN`.
- `*.tfstate`, `.env` e `.terraform/` também estão no `.gitignore`.
- Na EC2, o `.env` é criado com permissão `600`.

**Criptografia:** disco do RDS criptografado em repouso, e conexão Moodle → RDS com SSL (`PGSSLMODE=require`).

**IAM:** nenhum recurso IAM é criado e nenhuma chave AWS fica na instância. A EC2 usa o `LabInstanceProfile`.

**Ponto de atenção:** o Moodle é servido em HTTP, porque o Learner Lab não permite ACM nem Route 53.

---

## Escalabilidade

**Limitações atuais:**
- Uma única EC2, sem balanceador: ponto único de falha.
- `t3.micro` com 1 GB de RAM: atende poucos usuários.
- RDS Single-AZ.
- O `moodledata` fica no disco da EC2.
- A sessão do Learner Lab expira em ~4 horas.

**Evolução para produção:**
- **EC2:** Auto Scaling Group com Launch Template atrás de um Application Load Balancer, usando as duas subnets públicas que já existem.
- **Arquivos:** EFS para o `moodledata`, compartilhado entre instâncias.
- **Sessões:** ElastiCache (Redis).
- **Banco:** `multi_az = true` e classe maior (`db.t3.small` ou `db.r6g.large`).
- **HTTPS e domínio:** ACM no ALB e Route 53.
- **State remoto:** backend S3 com lock no DynamoDB.

---

## Custo Estimado

Uso contínuo (730 h/mês), `us-east-1`, On-Demand:

| Serviço | Configuração | USD/mês |
|---|---|---|
| EC2 | `t3.micro`, Linux, 730 h ($0,0104/h) | ~$7,59 |
| RDS PostgreSQL | `db.t3.micro`, Single-AZ, 730 h ($0,018/h) | ~$13,14 |
| EBS da EC2 | 30 GB gp3 ($0,08/GB-mês) | ~$2,40 |
| Armazenamento do RDS | 20 GB gp2 ($0,115/GB-mês) | ~$2,30 |
| Transferência de dados | ~10 GB de saída ($0,09/GB) | ~$0,90 |
| VPC, subnets, IGW, Route Table, SGs | Sem custo direto | $0,00 |
| **Total estimado** | | **~$26,33** |

> Valores calculados com os preços públicos On-Demand de us-east-1 listados na tabela. A [estimativa anterior na AWS Pricing Calculator](https://calculator.aws/#/estimate?id=9cdaa1d4099f120af9a90fa5be753b2d4801bbc0) usava EC2 `t3.medium` (~$30,37/mês, total ~$49,11). A troca para `t3.micro` reduz o custo mensal em cerca de US$ 22,78.
>
> Com os US$ 100 de crédito do Learner Lab, essa configuração dura cerca de 3,8 meses de uso contínuo. Na prática, o ambiente é destruído com `terraform destroy` ao fim de cada sessão.
