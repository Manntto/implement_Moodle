# Requirements Document

## Introduction

Este documento especifica os ajustes no módulo Terraform `terraform/modules/networking` do projeto Moodle na AWS (região us-east-1, AWS Learner Lab). Os ajustes padronizam os nomes dos outputs, adicionam uma segunda subnet pública em outra zona de disponibilidade, renomeiam os Security Groups e atualizam os módulos `database` e `compute`, o `terraform/main.tf` e os testes pytest que dependem dos nomes antigos.

## Glossary

- **Modulo_Networking**: Módulo Terraform em `terraform/modules/networking` que cria VPC, subnets, Internet Gateway, route tables e Security Groups.
- **Modulo_Database**: Módulo Terraform em `terraform/modules/database` que cria o `aws_db_subnet_group` e a instância RDS PostgreSQL.
- **Modulo_Compute**: Módulo Terraform em `terraform/modules/compute` que cria a instância EC2 do Moodle.
- **Configuracao_Raiz**: Arquivo `terraform/main.tf`, que instancia os três módulos e conecta seus outputs e variáveis.
- **VPC**: Recurso `aws_vpc.main` do Modulo_Networking.
- **Subnet_Publica_AZ1**: Recurso `aws_subnet.public` (10.0.1.0/24, `names[0]`).
- **Subnet_Publica_AZ2**: Recurso `aws_subnet.public_az2` (10.0.4.0/24, `names[1]`).
- **Subnet_Privada_AZ1**: Recurso `aws_subnet.private_az1` (10.0.2.0/24, `names[0]`).
- **Subnet_Privada_AZ2**: Recurso `aws_subnet.private_az2` (10.0.3.0/24, `names[1]`).
- **Route_Table_Publica**: Recurso `aws_route_table.public` com rota 0.0.0.0/0 para o Internet Gateway.
- **SG_App**: Recurso `aws_security_group.sg_app`, Security Group da instância EC2.
- **SG_DB**: Recurso `aws_security_group.sg_db`, Security Group do RDS.
- **Suite_Testes**: Conjunto de testes pytest no diretório `tests/`.
- **Validacao_Terraform**: Execução de `terraform fmt -check -recursive` e `terraform validate` em `terraform/`.

## Requirements

### Requisito 1

**User Story:** Como engenheiro de infraestrutura, quero outputs de rede com nomes padronizados, para que os demais módulos consumam identificadores consistentes.

#### Acceptance Criteria

1. THE Modulo_Networking SHALL expor o output `vpc_id` com o ID da VPC.
2. THE Modulo_Networking SHALL expor o output `public_subnet_ids` como lista contendo os IDs da Subnet_Publica_AZ1 e da Subnet_Publica_AZ2.
3. THE Modulo_Networking SHALL expor o output `private_subnet_ids` como lista contendo os IDs da Subnet_Privada_AZ1 e da Subnet_Privada_AZ2.
4. THE Modulo_Networking SHALL expor o output `ec2_subnet_id` com o ID da Subnet_Publica_AZ1.
5. THE Modulo_Networking SHALL expor o output `sg_app_id` com o ID do SG_App.
6. THE Modulo_Networking SHALL expor o output `sg_db_id` com o ID do SG_DB.
7. THE Modulo_Networking SHALL remover os outputs antigos `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id` e `security_group_rds_id`, sem manter aliases.

### Requisito 2

**User Story:** Como engenheiro de infraestrutura, quero uma segunda subnet pública em outra zona de disponibilidade, para que a VPC tenha subnets públicas em duas AZs.

#### Acceptance Criteria

1. THE Modulo_Networking SHALL declarar a variável `public_subnet_az2_cidr` do tipo `string` com valor padrão `10.0.4.0/24`.
2. THE Modulo_Networking SHALL criar o recurso `aws_subnet.public_az2` com `cidr_block` igual a `var.public_subnet_az2_cidr`, `availability_zone` igual a `data.aws_availability_zones.available.names[1]` e `map_public_ip_on_launch` igual a `true`.
3. THE Modulo_Networking SHALL associar a Subnet_Publica_AZ2 à Route_Table_Publica por meio de um `aws_route_table_association`.
4. THE Modulo_Networking SHALL manter a Subnet_Publica_AZ1 (10.0.1.0/24, `names[0]`), a Subnet_Privada_AZ1 (10.0.2.0/24, `names[0]`) e a Subnet_Privada_AZ2 (10.0.3.0/24, `names[1]`) como recursos individuais com os mesmos endereços de recurso e atributos, para evitar recriação.

### Requisito 3

**User Story:** Como engenheiro de infraestrutura, quero uma VPC com roteamento público e privado bem definido, para que somente as subnets públicas tenham acesso direto à internet.

#### Acceptance Criteria

1. THE Modulo_Networking SHALL criar a VPC com `cidr_block` 10.0.0.0/16, `enable_dns_support` igual a `true` e `enable_dns_hostnames` igual a `true`.
2. THE Modulo_Networking SHALL criar um Internet Gateway associado à VPC.
3. THE Modulo_Networking SHALL criar a Route_Table_Publica com uma rota de 0.0.0.0/0 para o Internet Gateway.
4. THE Modulo_Networking SHALL associar a Subnet_Publica_AZ1 à Route_Table_Publica.
5. THE Modulo_Networking SHALL manter a Subnet_Privada_AZ1 e a Subnet_Privada_AZ2 sem rota para a internet.

### Requisito 4

**User Story:** Como engenheiro de infraestrutura, quero Security Groups renomeados para app e banco, para que as regras de acesso reflitam as camadas da aplicação.

#### Acceptance Criteria

1. THE Modulo_Networking SHALL criar o recurso `aws_security_group.sg_app` com `name` igual a `moodle-sg-app` e tag `Name` igual a `sg-app`.
2. THE Modulo_Networking SHALL criar o recurso `aws_security_group.sg_db` com `name` igual a `moodle-sg-db` e tag `Name` igual a `sg-db`.
3. THE SG_App SHALL permitir tráfego de entrada TCP na porta 80 a partir de 0.0.0.0/0.
4. THE SG_App SHALL permitir tráfego de entrada TCP na porta 22 a partir de `var.allowed_ssh_cidr`.
5. THE SG_App SHALL permitir todo o tráfego de saída para 0.0.0.0/0.
6. THE SG_DB SHALL permitir tráfego de entrada TCP na porta 5432 somente a partir do SG_App, por meio de referência em `security_groups`.
7. THE SG_DB SHALL permitir todo o tráfego de saída para 0.0.0.0/0.
8. THE SG_DB SHALL declarar regras de entrada sem o atributo `cidr_blocks`.
9. THE Modulo_Networking SHALL remover os recursos `aws_security_group.ec2` e `aws_security_group.rds` e os nomes `moodle-sg-ec2` e `moodle-sg-rds`.

### Requisito 5

**User Story:** Como engenheiro de infraestrutura, quero que o módulo de banco de dados use os novos outputs, para que o RDS seja provisionado nas subnets privadas com o SG correto.

#### Acceptance Criteria

1. THE Modulo_Database SHALL declarar a variável `private_subnet_ids` do tipo `list(string)` e remover as variáveis `private_subnet_az1_id` e `private_subnet_az2_id`.
2. THE Modulo_Database SHALL usar `var.private_subnet_ids` como `subnet_ids` do `aws_db_subnet_group`.
3. THE Modulo_Database SHALL manter a variável `security_group_id` para o `vpc_security_group_ids` da instância RDS.
4. THE Configuracao_Raiz SHALL passar `module.networking.private_subnet_ids` para `private_subnet_ids` do Modulo_Database.
5. THE Configuracao_Raiz SHALL passar `module.networking.sg_db_id` para `security_group_id` do Modulo_Database.
6. THE Configuracao_Raiz SHALL passar `module.networking.vpc_id` para `vpc_id` do Modulo_Database.

### Requisito 6

**User Story:** Como engenheiro de infraestrutura, quero que o módulo de computação use os novos outputs, para que a EC2 seja criada na subnet pública com o SG de aplicação.

#### Acceptance Criteria

1. THE Configuracao_Raiz SHALL passar `module.networking.ec2_subnet_id` para `subnet_id` do Modulo_Compute.
2. THE Configuracao_Raiz SHALL passar `module.networking.sg_app_id` para `security_group_id` do Modulo_Compute.
3. THE Modulo_Compute SHALL receber `subnet_id` e `security_group_id` como variáveis de entrada e usá-las na instância EC2.
4. THE Configuracao_Raiz SHALL referenciar somente os outputs do Modulo_Networking definidos no Requisito 1.

### Requisito 7

**User Story:** Como mantenedor, quero que os testes pytest acompanhem os novos nomes, para que a Suite_Testes continue válida.

#### Acceptance Criteria

1. WHEN algum teste da Suite_Testes referenciar os nomes antigos de outputs, variáveis ou Security Groups, THE Suite_Testes SHALL ser atualizada para os nomes definidos nestes requisitos.
2. WHEN `pytest tests/` for executado, THE Suite_Testes SHALL concluir sem falhas.

### Requisito 8

**User Story:** Como aluno no AWS Learner Lab, quero respeitar as restrições do ambiente, para que o `terraform apply` funcione sem recursos não permitidos.

#### Acceptance Criteria

1. THE Modulo_Networking SHALL criar recursos somente na região us-east-1.
2. THE Modulo_Networking SHALL omitir recursos IAM.
3. THE Modulo_Networking SHALL omitir NAT Gateway.
4. THE Modulo_Networking SHALL omitir nomes de Security Group iniciados por `sg-`.
5. WHEN `terraform fmt -check -recursive` for executado em `terraform/`, THE Validacao_Terraform SHALL concluir com código de saída 0.
6. WHEN `terraform validate` for executado em `terraform/`, THE Validacao_Terraform SHALL concluir com código de saída 0.
