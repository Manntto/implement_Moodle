# TODO: Adicione outputs extras (ex: ARN do RDS) se outros modulos precisarem
output "db_address" {
  description = "Hostname do RDS (sem porta), consumido pelo modulo compute"
  value       = aws_db_instance.main.address
}

output "db_port" {
  description = "Porta do RDS PostgreSQL"
  value       = aws_db_instance.main.port
}

output "db_name" {
  description = "Nome do banco de dados criado no RDS"
  value       = aws_db_instance.main.db_name
}

output "db_username" {
  description = "Usuario master do RDS"
  value       = aws_db_instance.main.username
  sensitive   = true
}

output "db_password" {
  description = "Senha do usuario master do RDS (repassada a partir da variavel de entrada)"
  value       = var.db_password
  sensitive   = true
}
