package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import fr.aquasave.inventory.allocation.AllocationExclusionReason;
import fr.aquasave.inventory.allocation.StockoutRiskLevel;
import java.util.Map;

public record AllocationCandidateResponse(
        @JsonProperty("rank") Integer rank,
        @JsonProperty("warehouse_id") int warehouseId,
        @JsonProperty("warehouse_name") String warehouseName,
        @JsonProperty("eligible") boolean eligible,
        @JsonProperty("exclusion_reason") AllocationExclusionReason exclusionReason,
        @JsonProperty("available_quantity") long availableQuantity,
        @JsonProperty("product_quantity") long productQuantity,
        @JsonProperty("reserved_quantity") long reservedQuantity,
        @JsonProperty("capacity_units") long capacityUnits,
        @JsonProperty("free_capacity_units") long freeCapacityUnits,
        @JsonProperty("criteria") Map<String, Double> criteria,
        @JsonProperty("score") Double score,
        @JsonProperty("risk_level") StockoutRiskLevel riskLevel,
        @JsonProperty("score_breakdown") Map<String, Double> scoreBreakdown) {}
