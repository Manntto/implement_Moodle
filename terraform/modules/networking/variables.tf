# TODO: Ajuste os CIDRs se a faixa 10.0.0.0/16 colidir com outra VPC existente

variable "vpc_cidr" {
  type        = string
  description = "CIDR block da VPC"
  default     = "10.0.0.0/16"
}

variable "public_subnet_cidr" {
  type        = string
  description = "CIDR da subnet pública (us-east-1a)"
  default     = "10.0.1.0/24"
}

variable "public_subnet_az2_cidr" {
  type        = string
  description = "CIDR da subnet pública AZ-B (us-east-1b)"
  default     = "10.0.4.0/24"
}

variable "private_subnet_az1_cidr" {
  type        = string
  description = "CIDR da subnet privada AZ-A (us-east-1a) — usada pelo RDS"
  default     = "10.0.2.0/24"
}

variable "private_subnet_az2_cidr" {
  type        = string
  description = "CIDR da subnet privada AZ-B (us-east-1b) — exigida pelo aws_db_subnet_group"
  default     = "10.0.3.0/24"
}

variable "allowed_ssh_cidr" {
  type        = string
  description = "CIDR autorizado para SSH na EC2. Use seu IP: x.x.x.x/32. NÃO use 0.0.0.0/0 em produção."
}
