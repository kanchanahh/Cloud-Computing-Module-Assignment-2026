output "public_ip" {
  value = aws_instance.web.public_ip
}

output "website_url" {
  value = var.duckdns_domain != "" ? "http://${var.duckdns_domain}.duckdns.org" : "http://${aws_instance.web.public_ip}"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "s3_bucket" {
  value = aws_s3_bucket.files.bucket
}
