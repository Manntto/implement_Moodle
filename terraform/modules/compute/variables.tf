# TODO: Ajuste o default de instance_type para t3.large se a carga aumentar

variable "subnet_id" {
  type        = string
  description = "ID da subnet publica onde a EC2 sera criada"
}

variable "security_group_id" {
  type        = string
  description = "ID do Security Group da EC2"
}

variable "public_key_material" {
  type        = string
  description = "Conteudo da chave publica SSH"
}

variable "db_host" {
  type        = string
  description = "Hostname do RDS (output do modulo database)"
}

variable "db_port" {
  type        = string
  description = "Porta do PostgreSQL"
  default     = "5432"
}

variable "db_name" {
  type        = string
  description = "Nome do banco de dados Moodle"
}

variable "db_user" {
  type        = string
  description = "Usuario do banco de dados"
  sensitive   = true
}

variable "db_password" {
  type        = string
  description = "Senha do banco de dados"
  sensitive   = true
}

variable "instance_type" {
  type        = string
  description = "Tipo da instancia EC2 (o enunciado exige t3.micro; o user_data cria 2 GB de swap para o build e a instalacao do Moodle)"
  default     = "t3.micro"
}

variable "moodle_admin_password" {
  type        = string
  description = "Senha do administrador do Moodle. Informe via TF_VAR_moodle_admin_password ou terraform.tfvars."
  sensitive   = true
}

variable "repo_url" {
  type        = string
  description = "Repositorio Git clonado pela EC2 no boot. O Moodle e construido a partir do docker/Dockerfile desse repositorio."
  default     = "https://github.com/Manntto/implement_Moodle.git"
}

variable "repo_ref" {
  type        = string
  description = "Branch ou tag do repositorio usada no build do Moodle na EC2"
  default     = "main"
}
