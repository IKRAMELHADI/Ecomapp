package fr.aquasave.inventory.allocation;

import java.util.Objects;

public record SmartStockScoring(ScoringWeights weights, double criticalThreshold) {
    public static final double DEFAULT_CRITICAL_THRESHOLD = 0.20;

    public SmartStockScoring {
        Objects.requireNonNull(weights, "weights");
        if (!Double.isFinite(criticalThreshold) || criticalThreshold < 0.0 || criticalThreshold >= 1.0) {
            throw new IllegalArgumentException("criticalThreshold must be in [0, 1)");
        }
    }

    public static SmartStockScoring defaults() {
        return new SmartStockScoring(ScoringWeights.defaults(), DEFAULT_CRITICAL_THRESHOLD);
    }
}
