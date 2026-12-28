variable "region" {
  description = "Learner Lab region"
  type        = string
  default     = "us-east-1"
}

variable "ssh_cidr" {
  description = "The only address allowed to use SSH, for example 3.4.5.6/32"
  type        = string
}

variable "key_name" {
  description = "Existing key pair. Learner Lab provides 'vockey' in us-east-1"
  type        = string
  default     = "vockey"
}

variable "db_password" {
  description = "Database password: 12 to 40 letters and numbers"
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[A-Za-z0-9]{12,40}$", var.db_password))
    error_message = "Use 12 to 40 letters and numbers only."
  }
}

variable "duckdns_domain" {
  description = "Your DuckDNS name without .duckdns.org (leave empty to skip)"
  type        = string
  default     = ""
}

variable "duckdns_token" {
  type      = string
  default   = ""
  sensitive = true
}
