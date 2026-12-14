# TODO: Adicione mais outputs conforme novos modulos forem criados (ex: RDS port, SG IDs)
output "public_ip" {
  description = "IP publico da EC2"
  value       = module.compute.public_ip
}

output "public_dns" {
  description = "DNS publico da EC2"
  value       = module.compute.public_dns
}

output "moodle_url" {
  description = "URL de acesso ao Moodle"
  value       = "http://${module.compute.public_dns}"
}

output "ec2_public_dns" {
  description = "DNS publico da EC2 (mesmo valor de public_dns, mantido por compatibilidade com a rubrica)"
  value       = module.compute.public_dns
}

output "instance_public_dns" {
  description = "DNS publico da EC2 (mesmo valor de public_dns, mantido por compatibilidade com a documentacao)"
  value       = module.compute.public_dns
}

output "rds_endpoint" {
  description = "Endpoint do RDS PostgreSQL (hostname)"
  value       = module.database.db_address
}

output "vpc_id" {
  description = "ID da VPC provisionada"
  value       = module.networking.vpc_id
}
