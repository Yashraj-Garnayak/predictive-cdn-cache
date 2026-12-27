variable "subscription_id" {
  description = "Your Azure subscription ID (az account show --query id -o tsv)"
  type        = string
}

variable "my_ip" {
  description = "Your public IP; only this address may reach the VM (curl -s ifconfig.me)"
  type        = string

  validation {
    condition     = can(regex("^\\d{1,3}(\\.\\d{1,3}){3}$", var.my_ip))
    error_message = "my_ip must be a plain IPv4 address like 203.0.113.10 (no /32)."
  }
}

variable "prefix" {
  description = "Short name put in front of every resource"
  type        = string
  default     = "pcache"
}

variable "location" {
  description = "Azure region (student accounts: polandcentral, swedencentral, norwayeast, switzerlandnorth, germanywestcentral)"
  type        = string
  default     = "polandcentral"
}

variable "vm_size" {
  description = "B2s = 2 vCPU, 4 GB RAM: enough for Jenkins + the CDN containers"
  type        = string
  default     = "Standard_B2s"
}

variable "ssh_public_key_path" {
  description = "Public key used to log in to the VM"
  type        = string
  default     = "~/.ssh/id_ed25519.pub"
}

variable "repo_url" {
  description = "Git repository the VM clones on first boot"
  type        = string
  default     = "https://github.com/Yashraj-Garnayak/predictive-cdn-cache.git"
}

variable "shutdown_time" {
  description = "VM switches itself off every day at this time (HHMM, Berlin time) to save credit"
  type        = string
  default     = "2300"
}
