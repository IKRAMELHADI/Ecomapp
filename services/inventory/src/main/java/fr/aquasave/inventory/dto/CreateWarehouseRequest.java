package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;

public record CreateWarehouseRequest(@NotBlank @Size(max = 200) String name,
        @JsonProperty("capacity_units") @NotNull @Positive Integer capacityUnits) {}
