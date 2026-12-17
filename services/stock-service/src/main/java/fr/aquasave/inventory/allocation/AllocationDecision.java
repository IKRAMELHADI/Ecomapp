package fr.aquasave.inventory.allocation;

import java.util.List;

public record AllocationDecision(AllocationStrategyType strategy, int productId, int requestedQuantity,
                                 ScoringWeights weights, Integer selectedWarehouseId, String selectedWarehouseName,
                                 Double selectedScore, List<CandidateEvaluation> candidates) {
    public AllocationDecision {
        candidates = List.copyOf(candidates);
    }
}
