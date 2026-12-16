package fr.aquasave.inventory.allocation;

import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;

public final class AllocationEngine {
    private final Map<AllocationStrategyType, AllocationStrategy> strategies;

    public AllocationEngine() {
        this(List.of(new FirstFitStrategy(), new MaxAvailableStrategy(), new SmartStockStrategy()));
    }

    public AllocationEngine(List<AllocationStrategy> strategies) {
        var registered = new EnumMap<AllocationStrategyType, AllocationStrategy>(AllocationStrategyType.class);
        for (var strategy : List.copyOf(Objects.requireNonNull(strategies, "strategies"))) {
            Objects.requireNonNull(strategy, "strategy");
            if (registered.put(strategy.type(), strategy) != null) {
                throw new IllegalArgumentException("Duplicate strategy for " + strategy.type());
            }
        }
        for (var type : AllocationStrategyType.values()) {
            if (!registered.containsKey(type)) {
                throw new IllegalArgumentException("Missing strategy for " + type);
            }
        }
        this.strategies = Map.copyOf(registered);
    }

    public AllocationDecision allocate(AllocationRequest request, AllocationStrategyType strategy,
            List<AllocationCandidate> candidates, ScoringWeights weights) {
        return allocate(request, strategy, candidates, weights, SmartStockScoring.DEFAULT_CRITICAL_THRESHOLD);
    }

    public AllocationDecision allocate(AllocationRequest request, AllocationStrategyType strategy,
            List<AllocationCandidate> candidates, ScoringWeights weights, double criticalThreshold) {
        return strategies.get(Objects.requireNonNull(strategy, "strategy"))
                .allocate(request, candidates, weights, criticalThreshold);
    }

    public AllocationDecision allocate(AllocationRequest request, AllocationStrategyType strategy,
            List<AllocationCandidate> candidates) {
        return allocate(request, strategy, candidates, ScoringWeights.defaults());
    }
}
