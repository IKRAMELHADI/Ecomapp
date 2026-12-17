package fr.aquasave.inventory.allocation;

public record ScoringWeights(double availability, double capacityHeadroom, double unreservedRatio,
                             double remainingAfterReservation, double interWarehouseBalance,
                             double stockoutResilience) {
    public ScoringWeights(double availability, double capacityHeadroom, double unreservedRatio) {
        this(availability, capacityHeadroom, unreservedRatio, 0.0, 0.0, 0.0);
    }

    public ScoringWeights {
        double[] values = {availability, capacityHeadroom, unreservedRatio, remainingAfterReservation,
                interWarehouseBalance, stockoutResilience};
        double total = 0.0;
        for (double value : values) {
            if (!Double.isFinite(value) || value < 0.0) {
                throw new IllegalArgumentException("weights must be finite and non-negative");
            }
            total += value;
        }
        if (!Double.isFinite(total) || total <= 0.0) {
            throw new IllegalArgumentException("weights must have a positive finite sum");
        }
        availability = availability / total;
        capacityHeadroom = capacityHeadroom / total;
        unreservedRatio = unreservedRatio / total;
        remainingAfterReservation = remainingAfterReservation / total;
        interWarehouseBalance = interWarehouseBalance / total;
        stockoutResilience = stockoutResilience / total;
    }

    public static ScoringWeights defaults() {
        return new ScoringWeights(0.30, 0.15, 0.15, 0.15, 0.10, 0.15);
    }
}
