package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import fr.aquasave.inventory.allocation.AllocationDecision;
import fr.aquasave.inventory.allocation.AllocationStrategyType;
import fr.aquasave.inventory.allocation.CandidateEvaluation;
import fr.aquasave.inventory.allocation.CriterionScores;
import fr.aquasave.inventory.allocation.ScoringWeights;
import fr.aquasave.inventory.allocation.StockoutRiskLevel;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public record AllocationRecommendationResponse(
        @JsonProperty("recommended_warehouse_id") Integer recommendedWarehouseId,
        @JsonProperty("strategy") AllocationStrategyType strategy,
        @JsonProperty("score") Double score,
        @JsonProperty("candidates") List<AllocationCandidateResponse> candidates,
        @JsonProperty("excluded_candidates") List<AllocationCandidateResponse> excludedCandidates,
        @JsonProperty("available_before") Long availableBefore,
        @JsonProperty("available_after") Long availableAfter,
        @JsonProperty("risk_level") StockoutRiskLevel riskLevel,
        @JsonProperty("score_breakdown") Map<String, Double> scoreBreakdown) {

    public static AllocationRecommendationResponse from(AllocationDecision decision) {
        var candidates = decision.candidates().stream().filter(CandidateEvaluation::eligible)
                .map(item -> candidate(item, decision.weights())).toList();
        var excluded = decision.candidates().stream().filter(item -> !item.eligible())
                .map(item -> candidate(item, decision.weights())).toList();
        var selected = decision.selectedWarehouseId() == null ? java.util.Optional.<CandidateEvaluation>empty()
                : decision.candidates().stream().filter(CandidateEvaluation::eligible)
                .filter(item -> item.warehouseId() == decision.selectedWarehouseId())
                .findFirst();
        return new AllocationRecommendationResponse(
                decision.selectedWarehouseId(),
                decision.strategy(),
                decision.selectedScore(),
                candidates,
                excluded,
                selected.map(CandidateEvaluation::availableQuantity).orElse(null),
                selected.map(item -> item.availableQuantity() - decision.requestedQuantity()).orElse(null),
                selected.map(CandidateEvaluation::riskLevel).orElse(null),
                selected.map(item -> breakdown(item.criteria(), decision.weights())).orElse(null));
    }

    private static AllocationCandidateResponse candidate(CandidateEvaluation item, ScoringWeights weights) {
        var criteria = item.criteria();
        return new AllocationCandidateResponse(
                item.rank(),
                item.warehouseId(),
                item.warehouseName(),
                item.eligible(),
                item.exclusionReason(),
                item.availableQuantity(),
                item.productQuantity(),
                item.reservedQuantity(),
                item.capacityUnits(),
                item.freeCapacityUnits(),
                criteria == null ? null : criteria(criteria),
                item.score(),
                item.riskLevel(),
                criteria == null ? null : breakdown(criteria, weights));
    }

    private static Map<String, Double> criteria(CriterionScores scores) {
        var values = new LinkedHashMap<String, Double>();
        values.put("availability", scores.availability());
        values.put("capacity_headroom", scores.capacityHeadroom());
        values.put("unreserved_ratio", scores.unreservedRatio());
        values.put("remaining_after_reservation", scores.remainingAfterReservation());
        values.put("inter_warehouse_balance", scores.interWarehouseBalance());
        values.put("stockout_resilience", scores.stockoutResilience());
        return values;
    }

    private static Map<String, Double> breakdown(CriterionScores scores, ScoringWeights weights) {
        var values = new LinkedHashMap<String, Double>();
        values.put("availability", weights.availability() * scores.availability());
        values.put("capacity_headroom", weights.capacityHeadroom() * scores.capacityHeadroom());
        values.put("unreserved_ratio", weights.unreservedRatio() * scores.unreservedRatio());
        values.put("remaining_after_reservation",
                weights.remainingAfterReservation() * scores.remainingAfterReservation());
        values.put("inter_warehouse_balance",
                weights.interWarehouseBalance() * scores.interWarehouseBalance());
        values.put("stockout_resilience", weights.stockoutResilience() * scores.stockoutResilience());
        return values;
    }
}
