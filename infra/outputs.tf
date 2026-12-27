output "public_ip" {
  value = azurerm_public_ip.main.ip_address
}

output "resource_group" {
  value = azurerm_resource_group.main.name
}

output "vm_name" {
  value = azurerm_linux_virtual_machine.main.name
}

output "ssh" {
  value = "ssh azureuser@${azurerm_public_ip.main.ip_address}"
}

output "urls" {
  value = {
    dashboard       = "http://${azurerm_public_ip.main.ip_address}:8000"
    jenkins         = "http://${azurerm_public_ip.main.ip_address}:8080"
    edge_lru        = "http://${azurerm_public_ip.main.ip_address}:8081/metrics"
    edge_predictive = "http://${azurerm_public_ip.main.ip_address}:8082/metrics"
  }
}
