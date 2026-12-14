# TODO: Adicione outputs de route table IDs se precisar associar subnets extras

output "vpc_id" {
  description = "ID da VPC"
  value       = aws_vpc.main.id
}

output "public_subnet_ids" {
  description = "IDs das subnets publicas (AZ-A e AZ-B)"
  value       = [aws_subnet.public.id, aws_subnet.public_az2.id]
}

output "private_subnet_ids" {
  description = "IDs das subnets privadas (AZ-A e AZ-B), usadas pelo subnet group do RDS"
  value       = [aws_subnet.private_az1.id, aws_subnet.private_az2.id]
}

output "ec2_subnet_id" {
  description = "ID da subnet publica onde a EC2 e criada"
  value       = aws_subnet.public.id
}

output "sg_app_id" {
  description = "ID do Security Group da aplicacao (EC2)"
  value       = aws_security_group.sg_app.id
}

output "sg_db_id" {
  description = "ID do Security Group do banco (RDS)"
  value       = aws_security_group.sg_db.id
}
