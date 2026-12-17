package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

public record AllocationRecommendationRequest(
        @JsonProperty("product_id") @NotNull @Positive Integer productId,
        @JsonProperty("quantity") @NotNull @Positive Integer quantity,
        @JsonProperty("strategy") String strategy) {}
