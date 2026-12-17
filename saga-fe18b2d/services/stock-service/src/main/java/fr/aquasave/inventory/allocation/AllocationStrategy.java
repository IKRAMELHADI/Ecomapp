package fr.aquasave.inventory.allocation;

import java.util.List;

public interface AllocationStrategy {
    AllocationStrategyType type();

    AllocationDecision allocate(AllocationRequest request, List<AllocationCandidate> candidates, ScoringWeights weights);

    default AllocationDecision allocate(AllocationRequest request, List<AllocationCandidate> candidates,
            ScoringWeights weights, double criticalThreshold) {
        return allocate(request, candidates, weights);
    }
}
