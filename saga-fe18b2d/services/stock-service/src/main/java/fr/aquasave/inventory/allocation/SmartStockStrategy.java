package fr.aquasave.inventory.allocation;

import java.util.Comparator;
import java.util.List;

public final class SmartStockStrategy implements AllocationStrategy {
    @Override
    public AllocationStrategyType type() {
        return AllocationStrategyType.SMARTSTOCK;
    }

    @Override
    public AllocationDecision allocate(AllocationRequest request, List<AllocationCandidate> candidates,
            ScoringWeights weights) {
        return allocate(request, candidates, weights, SmartStockScoring.DEFAULT_CRITICAL_THRESHOLD);
    }

    @Override
    public AllocationDecision allocate(AllocationRequest request, List<AllocationCandidate> candidates,
            ScoringWeights weights, double criticalThreshold) {
        Comparator<AllocationSupport.Evaluated> order = Comparator
                .<AllocationSupport.Evaluated>comparingDouble(AllocationSupport.Evaluated::score)
                .reversed()
                .thenComparing(Comparator
                        .<AllocationSupport.Evaluated>comparingLong(item -> item.candidate().availableQuantity())
                        .reversed())
                .thenComparing(Comparator
                        .<AllocationSupport.Evaluated>comparingLong(item -> item.candidate().freeCapacityUnits())
                        .reversed())
                .thenComparingInt(item -> item.candidate().warehouseId());
        return AllocationSupport.decide(type(), request, candidates, weights, criticalThreshold, order);
    }
}
