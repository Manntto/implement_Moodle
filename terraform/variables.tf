# TODO: Adicione a variável aws_profile se usar múltiplos perfis AWS localmente

variable "aws_region" {
  type        = string
  description = "Regiao AWS onde a infraestrutura sera provisionada"
  default     = "us-east-1"
}

variable "public_key_material" {
  type        = string
  description = "Conteudo da chave publica SSH para o aws_key_pair da EC2. Gere com: ssh-keygen -t rsa -b 4096"
}

variable "db_username" {
  type        = string
  description = "Usuario do banco de dados RDS"
  sensitive   = true
}

variable "db_password" {
  type        = string
  description = "Senha do banco de dados RDS. Use uma senha forte."
  sensitive   = true
}

variable "db_name" {
  type        = string
  description = "Nome do banco de dados"
  default     = "moodle"
}

variable "allowed_ssh_cidr" {
  type        = string
  description = "CIDR autorizado para SSH na EC2. Use seu IP: x.x.x.x/32. NUNCA use 0.0.0.0/0 em producao."
}

variable "moodle_admin_password" {
  type        = string
  description = "Senha do administrador do Moodle. Informe via TF_VAR_moodle_admin_password ou terraform.tfvars."
  sensitive   = true
}

variable "repo_url" {
  type        = string
  description = "Repositorio Git que a EC2 clona para construir o Moodle a partir do docker/Dockerfile"
  default     = "https://github.com/Manntto/implement_Moodle.git"
}

variable "repo_ref" {
  type        = string
  description = "Branch ou tag do repositorio usada no build do Moodle na EC2"
  default     = "main"
}
