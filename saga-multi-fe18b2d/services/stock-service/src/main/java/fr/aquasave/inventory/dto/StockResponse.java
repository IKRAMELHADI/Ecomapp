package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;

public record StockResponse(@JsonProperty("product_id") int productId,
                            @JsonProperty("warehouse_id") int warehouseId,
                            int quantity,
                            @JsonProperty("reserved_quantity") int reservedQuantity,
                            @JsonProperty("available_quantity") int availableQuantity) {}
