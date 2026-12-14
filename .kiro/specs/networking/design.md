# Design Document

## Overview

Este documento descreve os ajustes no módulo Terraform `terraform/modules/networking` do projeto Moodle (AWS Learner Lab, us-east-1). As mudanças são:

- padronizar os outputs do módulo (`vpc_id`, `public_subnet_ids`, `private_subnet_ids`, `ec2_subnet_id`, `sg_app_id`, `sg_db_id`);
- adicionar a subnet pública `aws_subnet.public_az2` (10.0.4.0/24, `names[1]`);
- renomear os Security Groups para `sg_app` e `sg_db`;
- atualizar os módulos `database` e `compute`, o `terraform/main.tf` e os testes pytest que usam os nomes antigos.

Nenhum recurso existente é recriado. As subnets `public`, `private_az1` e `private_az2` mantêm endereço de recurso e atributos.

## Architecture

```mermaid
graph TB
    Internet((Internet))
    subgraph VPC["VPC moodle-vpc 10.0.0.0/16"]
        IGW[Internet Gateway moodle-igw]
        RT[Route Table pública<br/>0.0.0.0/0 -> IGW]
        subgraph AZ1["AZ names[0]"]
            PUB1["aws_subnet.public<br/>10.0.1.0/24"]
            PRV1["aws_subnet.private_az1<br/>10.0.2.0/24"]
            EC2["EC2 Moodle<br/>SG: sg_app"]
        end
        subgraph AZ2["AZ names[1]"]
            PUB2["aws_subnet.public_az2<br/>10.0.4.0/24"]
            PRV2["aws_subnet.private_az2<br/>10.0.3.0/24"]
        end
        DBSG["aws_db_subnet_group<br/>(PRV1 + PRV2)"]
        RDS["RDS PostgreSQL<br/>SG: sg_db"]
    end
    Internet --> IGW --> RT
    RT --> PUB1
    RT --> PUB2
    PUB1 --- EC2
    PRV1 --- DBSG
    PRV2 --- DBSG
    DBSG --- RDS
    EC2 -->|TCP 5432| RDS
```

As subnets privadas não têm associação com a Route_Table_Publica e não têm rota para a internet. A EC2 fica na subnet pública da AZ1 (`ec2_subnet_id`). O RDS usa o subnet group formado pelas duas subnets privadas.

### Fluxo de dados entre módulos

```mermaid
graph LR
    N[module.networking] -->|private_subnet_ids, sg_db_id, vpc_id| D[module.database]
    N -->|ec2_subnet_id, sg_app_id| C[module.compute]
    D -->|db_address, db_port| C
```

## Decisões de design

| Decisão | Escolha | Motivo |
|---|---|---|
| CIDRs | VPC 10.0.0.0/16; públicas 10.0.1.0/24 (AZ1) e 10.0.4.0/24 (AZ2); privadas 10.0.2.0/24 (AZ1) e 10.0.3.0/24 (AZ2) | 10.0.1.0/24 a 10.0.3.0/24 já existem. A nova subnet pública usa 10.0.4.0/24, que está livre e não sobrepõe nenhuma outra. |
| Subnets como recursos individuais | Quatro blocos `aws_subnet` separados, sem `count` nem `for_each` | Com `count`/`for_each`, os endereços mudariam (`aws_subnet.public` viraria `aws_subnet.public[0]`). O Terraform destruiria e recriaria subnets, e isso derrubaria EC2 e RDS que dependem delas. Blocos individuais preservam os endereços. Seria possível usar `moved`, mas isso acrescenta complexidade sem ganho. |
| Nomes dos SGs | `name = "moodle-sg-app"` / `"moodle-sg-db"`, tag `Name = "sg-app"` / `"sg-db"` | A AWS proíbe nomes de Security Group que começam com `sg-`, porque esse prefixo é reservado aos IDs. O prefixo `moodle-` evita o erro e a tag `Name` mantém o rótulo curto `sg-*` no console. |
| Sem NAT Gateway | Nenhum `aws_nat_gateway` nem EIP | O Learner Lab restringe o recurso e ele tem custo por hora. A EC2 está na subnet pública com IP público e o RDS não precisa de saída para a internet. |
| AZs por data source | `data.aws_availability_zones.available` com `names[0]` e `names[1]` | Evita AZ fixa no código. Funciona em qualquer conta ou região, e a região do Learner Lab é us-east-1. |
| Sem IAM | Nenhum recurso `aws_iam_*` | Restrição do Learner Lab. |
| Sem aliases de outputs | Outputs antigos removidos | Evita dois nomes para o mesmo valor. `main.tf` é o único consumidor e é atualizado junto. |
| Ingress do SG_DB | Somente `security_groups = [aws_security_group.sg_app.id]` | Restringe o acesso ao banco à EC2 por referência de SG, sem depender de CIDR. |

## Components and Interfaces

### Módulo `networking`

Variáveis de entrada (`variables.tf`):

| Variável | Tipo | Default | Observação |
|---|---|---|---|
| `vpc_cidr` | `string` | `10.0.0.0/16` | existente |
| `public_subnet_cidr` | `string` | `10.0.1.0/24` | existente (Subnet_Publica_AZ1) |
| `public_subnet_az2_cidr` | `string` | `10.0.4.0/24` | **nova** (Subnet_Publica_AZ2) |
| `private_subnet_az1_cidr` | `string` | `10.0.2.0/24` | existente |
| `private_subnet_az2_cidr` | `string` | `10.0.3.0/24` | existente |
| `allowed_ssh_cidr` | `string` | sem default | existente, obrigatória |

Outputs (`outputs.tf`):

| Output | Valor | Tipo |
|---|---|---|
| `vpc_id` | `aws_vpc.main.id` | `string` |
| `public_subnet_ids` | `[aws_subnet.public.id, aws_subnet.public_az2.id]` | `list(string)` |
| `private_subnet_ids` | `[aws_subnet.private_az1.id, aws_subnet.private_az2.id]` | `list(string)` |
| `ec2_subnet_id` | `aws_subnet.public.id` | `string` |
| `sg_app_id` | `aws_security_group.sg_app.id` | `string` |
| `sg_db_id` | `aws_security_group.sg_db.id` | `string` |

Removidos: `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id`, `security_group_rds_id`.

### Trechos de `main.tf` do networking

```hcl
resource "aws_subnet" "public_az2" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = var.public_subnet_az2_cidr
  availability_zone       = data.aws_availability_zones.available.names[1]
  map_public_ip_on_launch = true

  tags = {
    Name = "moodle-subnet-public-az2"
  }
}

resource "aws_route_table_association" "public_az2" {
  subnet_id      = aws_subnet.public_az2.id
  route_table_id = aws_route_table.public.id
}

resource "aws_security_group" "sg_app" {
  name        = "moodle-sg-app"
  description = "Security Group da instancia EC2 Moodle"
  vpc_id      = aws_vpc.main.id

  ingress {
    description = "HTTP publico"
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  ingress {
    description = "SSH restrito ao CIDR do administrador"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = [var.allowed_ssh_cidr]
  }

  egress {
    description = "Egresso irrestrito"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "sg-app"
  }
}

resource "aws_security_group" "sg_db" {
  name        = "moodle-sg-db"
  description = "Security Group do RDS PostgreSQL - acesso apenas da EC2"
  vpc_id      = aws_vpc.main.id

  ingress {
    description     = "PostgreSQL apenas do SG da aplicacao"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.sg_app.id]
  }

  egress {
    description = "Egresso irrestrito"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "sg-db"
  }
}
```

A associação `aws_route_table_association.public` (AZ1) continua com o mesmo endereço. Os recursos `aws_security_group.ec2` e `aws_security_group.rds` saem do arquivo. Como o endereço do SG muda, o Terraform recria os SGs em um `apply`. Isso é aceito pelo requisito, porque o rename é parte da mudança.

### Módulo `database`

- `variables.tf`: remove `private_subnet_az1_id` e `private_subnet_az2_id`. Adiciona `variable "private_subnet_ids" { type = list(string) }`. `vpc_id` e `security_group_id` permanecem.
- `main.tf`: `aws_db_subnet_group.main.subnet_ids = var.private_subnet_ids`. `vpc_security_group_ids` continua usando `var.security_group_id`.

### Módulo `compute`

Sem mudança de interface. `subnet_id` e `security_group_id` já existem e são usadas pela instância EC2. Só os valores passados pela raiz mudam.

### Configuração raiz (`terraform/main.tf`)

```hcl
module "database" {
  source = "./modules/database"

  vpc_id             = module.networking.vpc_id
  private_subnet_ids = module.networking.private_subnet_ids
  security_group_id  = module.networking.sg_db_id

  db_name     = var.db_name
  db_username = var.db_username
  db_password = var.db_password
}

module "compute" {
  source = "./modules/compute"

  subnet_id         = module.networking.ec2_subnet_id
  security_group_id = module.networking.sg_app_id
  # demais argumentos inalterados
}
```

### Testes pytest

Testes em `tests/` que citem `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id`, `security_group_rds_id`, `moodle-sg-ec2`, `moodle-sg-rds` ou `aws_security_group.ec2/rds` são atualizados para os novos nomes. Os novos testes ficam em `tests/test_networking_module.py`. Eles leem os arquivos `.tf` como texto e extraem blocos por regex, sem dependência de HCL. Se `python-hcl2` estiver instalado, ele pode substituir a regex.

## Data Models

Modelo estático extraído dos `.tf` pelos testes:

```python
@dataclass
class Subnet:
    address: str        # ex.: "aws_subnet.public_az2"
    cidr_var: str       # ex.: "public_subnet_az2_cidr"
    az_index: int       # 0 ou 1
    is_public: bool

EXPECTED_SUBNETS = [
    Subnet("aws_subnet.public",       "public_subnet_cidr",      0, True),
    Subnet("aws_subnet.public_az2",   "public_subnet_az2_cidr",  1, True),
    Subnet("aws_subnet.private_az1",  "private_subnet_az1_cidr", 0, False),
    Subnet("aws_subnet.private_az2",  "private_subnet_az2_cidr", 1, False),
]
EXPECTED_OUTPUTS = {"vpc_id", "public_subnet_ids", "private_subnet_ids",
                    "ec2_subnet_id", "sg_app_id", "sg_db_id"}
LEGACY_NAMES = ["public_subnet_id", "private_subnet_az1_id", "private_subnet_az2_id",
                "security_group_ec2_id", "security_group_rds_id",
                "aws_security_group.ec2", "aws_security_group.rds",
                "moodle-sg-ec2", "moodle-sg-rds"]
```

## Error Handling

| Situação | Tratamento |
|---|---|
| `allowed_ssh_cidr` ausente | Sem default. O Terraform falha no `plan`, o que obriga o usuário a informar. |
| Nome de SG começando com `sg-` | A AWS rejeita no `apply`. O nome usa o prefixo `moodle-` e os testes verificam isso antes. |
| Região com menos de 2 AZs disponíveis | `names[1]` falha no `plan`. Em us-east-1 isso não ocorre. |
| Referência a output removido em `main.tf` | `terraform validate` falha com "Unsupported attribute". |
| Sobreposição de CIDR entre subnets | A API da AWS rejeita no `apply`. Os defaults são disjuntos. |
| Terraform não instalado no ambiente de testes | Os testes pytest são estáticos e não dependem dele. `fmt` e `validate` rodam como etapas separadas. |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

As propriedades abaixo são verificadas estaticamente sobre os arquivos `.tf` (ou sobre o `terraform plan -json`, quando disponível). Em pytest, o `hypothesis` amostra elementos dos conjuntos (`sampled_from`) com no mínimo 100 iterações. Os critérios com valores fixos (nomes de outputs, atributos da VPC, regras 80/22) são cobertos por testes de exemplo.

### Property 1: Nomes legados ausentes

For any nome legado em `LEGACY_NAMES` (outputs, variáveis, endereços de recurso e nomes de SG antigos) e for any arquivo `.tf` em `terraform/`, o arquivo não contém esse nome.

**Validates: Requirements 1.7, 4.9**

### Property 2: Toda subnet pública está associada à route table pública

For any subnet pública em `EXPECTED_SUBNETS` (`public` e `public_az2`), existe um `aws_route_table_association` cujo `subnet_id` referencia essa subnet e cujo `route_table_id` referencia `aws_route_table.public`.

**Validates: Requirements 2.3, 3.4**

### Property 3: Subnets privadas não têm rota para a internet

For any subnet privada em `EXPECTED_SUBNETS` (`private_az1` e `private_az2`), nenhum `aws_route_table_association` a liga à `aws_route_table.public`, e nenhuma outra route table com rota para o Internet Gateway a referencia.

**Validates: Requirements 3.5**

### Property 4: Subnets preservam endereço e atributos

For any subnet em `EXPECTED_SUBNETS`, o bloco `aws_subnet.<nome>` existe como recurso individual (sem `count` nem `for_each`), seu `cidr_block` é `var.<cidr_var>`, sua `availability_zone` é `data.aws_availability_zones.available.names[<az_index>]`, e `map_public_ip_on_launch = true` vale se e somente se a subnet é pública.

**Validates: Requirements 2.2, 2.4**

### Property 5: CIDRs padrão são válidos e disjuntos

For any par de subnets distintas em `EXPECTED_SUBNETS`, os CIDRs padrão extraídos de `variables.tf` não se sobrepõem, e todos estão contidos em `vpc_cidr` (10.0.0.0/16). A verificação usa o módulo `ipaddress`.

**Validates: Requirements 2.1, 2.4, 3.1**

### Property 6: Ingress do SG_DB só por referência de SG

For any bloco `ingress` de `aws_security_group.sg_db`, o bloco contém `security_groups` referenciando `aws_security_group.sg_app` e não contém `cidr_blocks`.

**Validates: Requirements 4.6, 4.8**

### Property 7: Referências à rede na raiz existem como outputs

For any expressão `module.networking.<nome>` em `terraform/main.tf`, `<nome>` pertence a `EXPECTED_OUTPUTS`, e `EXPECTED_OUTPUTS` é igual ao conjunto de outputs declarados em `outputs.tf` do networking. Os pares argumento/valor de database e compute coincidem com o definido nos Requisitos 5 e 6.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 5.4, 5.5, 5.6, 6.1, 6.2, 6.4**

### Property 8: Restrições do Learner Lab

For any recurso declarado em `terraform/modules/networking`, o tipo não começa com `aws_iam_` e não é `aws_nat_gateway`. For any `aws_security_group`, o valor de `name` não começa com `sg-`.

**Validates: Requirements 8.2, 8.3, 8.4**

## Testing Strategy

Abordagem dupla: testes de exemplo cobrem valores fixos, e testes de propriedade cobrem as invariantes acima.

**Testes de exemplo (pytest)**
- Os outputs `vpc_id`, `public_subnet_ids`, `private_subnet_ids`, `ec2_subnet_id`, `sg_app_id` e `sg_db_id` existem com as expressões da tabela (Req. 1.1 a 1.6).
- `public_subnet_az2_cidr` é `string` com default `10.0.4.0/24` (Req. 2.1).
- VPC com 10.0.0.0/16 e DNS habilitado, IGW e rota 0.0.0.0/0 (Req. 3.1 a 3.3).
- `sg_app` e `sg_db`: nomes `moodle-sg-app` e `moodle-sg-db`, tags `sg-app` e `sg-db`, regras 80, 22, 5432 e egress (Req. 4.1 a 4.5, 4.7).
- `database` declara `private_subnet_ids` como `list(string)`, usa a variável no subnet group e não declara as variáveis antigas (Req. 5.1 a 5.3). `compute` mantém `subnet_id` e `security_group_id` (Req. 6.3).

**Testes de propriedade (pytest + hypothesis)**
- Um teste por propriedade (Property 1 a 8) em `tests/test_networking_module.py`, com `@settings(max_examples=100)`.
- Cada teste traz o comentário `Feature: networking, Property N: <título>`, no mesmo padrão dos testes existentes.
- Geradores: `st.sampled_from(LEGACY_NAMES)`, `st.sampled_from(EXPECTED_SUBNETS)` e `st.sampled_from` de pares de subnets. O domínio é finito, e por isso os testes são exaustivos na prática.

**Validação do Terraform**
- `terraform fmt -check -recursive` em `terraform/`, com código de saída 0 (Req. 8.5).
- `terraform validate` em `terraform/` após `terraform init -backend=false`, com código de saída 0 (Req. 8.6).
- Opcional: `terraform plan -json` e checagem de que as subnets `public`, `private_az1` e `private_az2` não aparecem como `delete`/`replace` em um estado já aplicado.

**Suíte completa**
- `pytest tests/` sem falhas, com os testes antigos atualizados para os novos nomes (Req. 7.1 e 7.2).

**Não coberto por teste automatizado**
- Região us-east-1 (Req. 8.1): configuração do provider, verificada por inspeção.
- Que a AWS aceita o `apply` no Learner Lab: verificação manual.
