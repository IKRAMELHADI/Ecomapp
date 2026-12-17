package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;

public record WarehouseResponse(int id, String name, @JsonProperty("capacity_units") int capacityUnits) {}
