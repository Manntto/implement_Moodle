# Implementation Plan: Ajustes no módulo networking

## Overview

Os ajustes seguem a ordem: módulo `networking` (variável, subnet, SGs, outputs), módulo `database`, ligação na raiz `terraform/main.tf`, testes pytest e validação final. Os recursos `aws_subnet.public`, `private_az1` e `private_az2` mantêm endereço e atributos. A linguagem é HCL (Terraform) e Python (pytest + hypothesis).

## Tasks

- [x] 1. Ajustar o módulo `terraform/modules/networking`
  - [x] 1.1 Declarar a variável `public_subnet_az2_cidr`
    - Em `variables.tf`, adicionar `public_subnet_az2_cidr` do tipo `string` com default `10.0.4.0/24`
    - _Requisitos: 2.1_

  - [x] 1.2 Criar `aws_subnet.public_az2` e sua associação à route table pública
    - Em `main.tf`, criar a subnet com `cidr_block = var.public_subnet_az2_cidr`, `availability_zone = data.aws_availability_zones.available.names[1]` e `map_public_ip_on_launch = true`
    - Criar `aws_route_table_association.public_az2` apontando para `aws_route_table.public`
    - Não alterar os endereços nem os atributos das subnets `public`, `private_az1` e `private_az2`
    - _Requisitos: 2.2, 2.3, 2.4, 3.4, 3.5_

  - [x] 1.3 Substituir os Security Groups `ec2` e `rds` por `sg_app` e `sg_db`
    - Em `main.tf`, remover `aws_security_group.ec2` e `aws_security_group.rds`
    - Criar `sg_app` (`name = "moodle-sg-app"`, tag `Name = "sg-app"`, ingress 80 e 22, egress total)
    - Criar `sg_db` (`name = "moodle-sg-db"`, tag `Name = "sg-db"`, ingress 5432 só por `security_groups = [aws_security_group.sg_app.id]`, sem `cidr_blocks`, egress total)
    - _Requisitos: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 8.4_

  - [x] 1.4 Padronizar os outputs do módulo
    - Em `outputs.tf`, declarar `vpc_id`, `public_subnet_ids`, `private_subnet_ids`, `ec2_subnet_id`, `sg_app_id` e `sg_db_id`
    - Remover `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id` e `security_group_rds_id`, sem aliases
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7_

- [x] 2. Ajustar o módulo `terraform/modules/database`
  - [x] 2.1 Trocar as variáveis de subnet por `private_subnet_ids`
    - Em `variables.tf`, remover `private_subnet_az1_id` e `private_subnet_az2_id` e declarar `private_subnet_ids` como `list(string)`
    - Em `main.tf`, usar `var.private_subnet_ids` em `aws_db_subnet_group.main.subnet_ids`
    - Manter `security_group_id` em `vpc_security_group_ids`
    - _Requisitos: 5.1, 5.2, 5.3_

- [x] 3. Ligar os módulos em `terraform/main.tf`
  - [x] 3.1 Atualizar as chamadas de `database` e `compute`
    - `database`: `vpc_id = module.networking.vpc_id`, `private_subnet_ids = module.networking.private_subnet_ids`, `security_group_id = module.networking.sg_db_id`
    - `compute`: `subnet_id = module.networking.ec2_subnet_id`, `security_group_id = module.networking.sg_app_id`
    - Referenciar somente os outputs definidos no Requisito 1
    - _Requisitos: 5.4, 5.5, 5.6, 6.1, 6.2, 6.3, 6.4_

- [x] 4. Checkpoint - Garantir que a configuração Terraform está consistente
  - Garantir que todos os testes passam, perguntar ao usuário se surgirem dúvidas.

- [x] 5. Atualizar e criar os testes pytest
  - [x] 5.1 Atualizar os testes existentes em `tests/` que usam nomes antigos
    - Trocar `public_subnet_id`, `private_subnet_az1_id`, `private_subnet_az2_id`, `security_group_ec2_id`, `security_group_rds_id`, `moodle-sg-ec2`, `moodle-sg-rds` e `aws_security_group.ec2/rds` pelos novos nomes
    - _Requisitos: 7.1_

  - [x] 5.2 Criar `tests/test_networking_module.py` com helpers e testes de exemplo
    - Ler os `.tf` como texto e extrair blocos por regex; definir `EXPECTED_SUBNETS`, `EXPECTED_OUTPUTS` e `LEGACY_NAMES`
    - Testes de exemplo: outputs, variável `public_subnet_az2_cidr`, VPC/IGW/rota, regras e nomes dos SGs, variável `private_subnet_ids` no `database`, variáveis do `compute`
    - _Requisitos: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 2.1, 3.1, 3.2, 3.3, 4.1, 4.2, 4.3, 4.4, 4.5, 4.7, 5.1, 5.2, 5.3, 6.3_

  - [x]* 5.3 Escrever teste de propriedade para nomes legados ausentes
    - **Property 1: Nomes legados ausentes**
    - **Valida: Requisitos 1.7, 4.9**

  - [x]* 5.4 Escrever teste de propriedade para associação das subnets públicas
    - **Property 2: Toda subnet pública está associada à route table pública**
    - **Valida: Requisitos 2.3, 3.4**

  - [x]* 5.5 Escrever teste de propriedade para subnets privadas sem rota para a internet
    - **Property 3: Subnets privadas não têm rota para a internet**
    - **Valida: Requisitos 3.5**

  - [x]* 5.6 Escrever teste de propriedade para endereço e atributos das subnets
    - **Property 4: Subnets preservam endereço e atributos**
    - **Valida: Requisitos 2.2, 2.4**

  - [x]* 5.7 Escrever teste de propriedade para CIDRs válidos e disjuntos
    - **Property 5: CIDRs padrão são válidos e disjuntos**
    - **Valida: Requisitos 2.1, 2.4, 3.1**

  - [x]* 5.8 Escrever teste de propriedade para o ingress do SG_DB
    - **Property 6: Ingress do SG_DB só por referência de SG**
    - **Valida: Requisitos 4.6, 4.8**

  - [x]* 5.9 Escrever teste de propriedade para referências à rede na raiz
    - **Property 7: Referências à rede na raiz existem como outputs**
    - **Valida: Requisitos 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 5.4, 5.5, 5.6, 6.1, 6.2, 6.4**

  - [x]* 5.10 Escrever teste de propriedade para as restrições do Learner Lab
    - **Property 8: Restrições do Learner Lab**
    - **Valida: Requisitos 8.2, 8.3, 8.4**

- [x] 6. Validação final
  - [x] 6.1 Validar o Terraform
    - Executar `terraform fmt -check -recursive` em `terraform/`, corrigindo a formatação se necessário
    - Executar `terraform init -backend=false` e `terraform validate` em `terraform/`
    - _Requisitos: 8.5, 8.6_

  - [x] 6.2 Executar a suíte de testes
    - Executar `pytest tests/` e corrigir falhas
    - _Requisitos: 7.2_

- [x] 7. Checkpoint final - Garantir que todos os testes passam
  - Garantir que todos os testes passam, perguntar ao usuário se surgirem dúvidas.

## Notes

- Tarefas marcadas com `*` são opcionais e podem ser puladas para um MVP mais rápido
- Cada tarefa referencia requisitos específicos para rastreabilidade
- Os testes de propriedade usam pytest + hypothesis com `@settings(max_examples=100)` e o comentário `Feature: networking, Property N: <título>`
- O `terraform apply` não faz parte deste plano

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "1.4", "2.1"] },
    { "id": 1, "tasks": ["1.3"] },
    { "id": 2, "tasks": ["3.1"] },
    { "id": 3, "tasks": ["5.1", "5.2"] },
    { "id": 4, "tasks": ["5.3"] },
    { "id": 5, "tasks": ["5.4"] },
    { "id": 6, "tasks": ["5.5"] },
    { "id": 7, "tasks": ["5.6"] },
    { "id": 8, "tasks": ["5.7"] },
    { "id": 9, "tasks": ["5.8"] },
    { "id": 10, "tasks": ["5.9"] },
    { "id": 11, "tasks": ["5.10"] },
    { "id": 12, "tasks": ["6.1", "6.2"] }
  ]
}
```
