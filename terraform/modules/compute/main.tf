# TODO: Ajuste instance_type se precisar de mais recursos (ex: t3.large para produção)

# Data source para obter a AMI mais recente do Amazon Linux 2023
data "aws_ami" "amazon_linux_2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-*-x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }

  filter {
    name   = "state"
    values = ["available"]
  }
}

# Data source para o LabRole pre-existente no AWS Learn Lab
# NUNCA declarar resource "aws_iam_role" ou resource "aws_iam_instance_profile"
data "aws_iam_instance_profile" "lab_role" {
  name = "LabInstanceProfile"
}

# Par de chaves SSH
resource "aws_key_pair" "moodle" {
  key_name   = "moodle-key"
  public_key = var.public_key_material

  tags = {
    Name = "moodle-key"
  }
}

# Instancia EC2 com Moodle
resource "aws_instance" "moodle" {
  ami                    = data.aws_ami.amazon_linux_2023.id
  instance_type          = var.instance_type
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [var.security_group_id]
  key_name               = aws_key_pair.moodle.key_name
  iam_instance_profile   = data.aws_iam_instance_profile.lab_role.name

  # Script de boot: instala Docker e sobe Moodle automaticamente
  user_data = templatefile("${path.module}/user_data.sh", {
    repo_url              = var.repo_url
    repo_ref              = var.repo_ref
    db_host               = var.db_host
    db_port               = var.db_port
    db_name               = var.db_name
    db_user               = var.db_user
    db_password           = var.db_password
    moodle_admin_password = var.moodle_admin_password
  })

  # Mudancas no user_data recriam a EC2, porque o script so roda no primeiro boot
  user_data_replace_on_change = true

  root_block_device {
    volume_size = 30
    volume_type = "gp3"
  }

  tags = {
    Name = "moodle-ec2"
  }
}
