# TODO: Mude instance_class para db.t3.small se a carga do banco aumentar

# Subnet group do RDS — obrigatoriamente em 2 AZs distintas
resource "aws_db_subnet_group" "main" {
  name       = "moodle-db-subnet-group"
  subnet_ids = var.private_subnet_ids

  tags = {
    Name = "moodle-db-subnet-group"
  }
}

# Instancia RDS PostgreSQL 15
resource "aws_db_instance" "main" {
  identifier        = var.db_identifier
  engine            = "postgres"
  engine_version    = "15"
  instance_class    = "db.t3.micro"
  allocated_storage = 20
  storage_type      = "gp2"

  # Criptografia em repouso com a chave gerenciada pela AWS (aws/rds)
  storage_encrypted = true

  db_name  = var.db_name
  username = var.db_username
  password = var.db_password

  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [var.security_group_id]

  # Segurança: RDS sem acesso publico — apenas pela VPC
  publicly_accessible = false

  # Permite destruir sem bloquear em snapshot final
  skip_final_snapshot = true

  # Retencao minima de backup (1 dia)
  backup_retention_period = 1

  tags = {
    Name = "moodle-rds"
  }
}
