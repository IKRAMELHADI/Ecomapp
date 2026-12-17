package fr.aquasave.inventory.allocation;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;

final class AllocationSupport {
    private AllocationSupport() {}

    record Evaluated(AllocationCandidate candidate, CriterionScores criteria, double score,
                     AllocationExclusionReason exclusionReason, StockoutRiskLevel riskLevel) {
        boolean eligible() {
            return exclusionReason == null;
        }
    }

    static AllocationDecision decide(AllocationStrategyType type, AllocationRequest request,
            List<AllocationCandidate> candidates, ScoringWeights weights, Comparator<Evaluated> eligibleOrder) {
        return decide(type, request, candidates, weights, SmartStockScoring.DEFAULT_CRITICAL_THRESHOLD, eligibleOrder);
    }

    static AllocationDecision decide(AllocationStrategyType type, AllocationRequest request,
            List<AllocationCandidate> candidates, ScoringWeights weights, double criticalThreshold,
            Comparator<Evaluated> eligibleOrder) {
        Objects.requireNonNull(type, "type");
        Objects.requireNonNull(request, "request");
        Objects.requireNonNull(weights, "weights");
        Objects.requireNonNull(eligibleOrder, "eligibleOrder");
        if (!Double.isFinite(criticalThreshold) || criticalThreshold < 0.0 || criticalThreshold >= 1.0) {
            throw new IllegalArgumentException("criticalThreshold must be in [0, 1)");
        }
        List<AllocationCandidate> input = List.copyOf(Objects.requireNonNull(candidates, "candidates"));
        var seen = new HashSet<Integer>();
        for (var candidate : input) {
            if (!seen.add(candidate.warehouseId())) {
                throw new IllegalArgumentException("duplicate warehouseId: " + candidate.warehouseId());
            }
        }
        long maxAvailable = input.stream()
                .filter(candidate -> candidate.availableQuantity() >= request.quantity())
                .mapToLong(AllocationCandidate::availableQuantity)
                .max()
                .orElse(0L);
        long maxRemaining = input.stream()
                .filter(candidate -> candidate.availableQuantity() >= request.quantity())
                .mapToLong(candidate -> candidate.availableQuantity() - request.quantity())
                .max()
                .orElse(0L);
        long totalAvailable = input.stream().mapToLong(AllocationCandidate::availableQuantity).sum();
        long activeWarehouses = input.stream().filter(candidate -> candidate.availableQuantity() > 0).count();
        var evaluated = new ArrayList<Evaluated>(input.size());
        for (var candidate : input) {
            long available = candidate.availableQuantity();
            if (available < request.quantity()) {
                var reason = available <= 0
                        ? AllocationExclusionReason.NO_AVAILABLE_STOCK
                        : AllocationExclusionReason.INSUFFICIENT_AVAILABLE;
                evaluated.add(new Evaluated(candidate, null, 0.0, reason, null));
                continue;
            }
            long remaining = available - request.quantity();
            double availabilityScore = maxAvailable > 0 ? (double) available / maxAvailable : 0.0;
            double capacityHeadroom = candidate.capacityUnits() > 0
                    ? clamp((double) candidate.freeCapacityUnits() / candidate.capacityUnits())
                    : 0.0;
            double unreservedRatio = candidate.productQuantity() > 0
                    ? clamp((double) available / candidate.productQuantity())
                    : 0.0;
            double remainingScore = maxRemaining > 0 ? clamp((double) remaining / maxRemaining) : 0.0;
            double balanceScore = totalAvailable > 0 && activeWarehouses > 0
                    ? clamp(1.0 - Math.abs((double) available / totalAvailable - 1.0 / activeWarehouses))
                    : 0.0;
            double criticalQuantity = criticalThreshold * candidate.productQuantity();
            double stockoutResilience = clamp((remaining - criticalQuantity)
                    / Math.max(1.0, candidate.productQuantity() - criticalQuantity));
            double score = weights.availability() * availabilityScore
                    + weights.capacityHeadroom() * capacityHeadroom
                    + weights.unreservedRatio() * unreservedRatio
                    + weights.remainingAfterReservation() * remainingScore
                    + weights.interWarehouseBalance() * balanceScore
                    + weights.stockoutResilience() * stockoutResilience;
            var criteria = new CriterionScores(availabilityScore, capacityHeadroom, unreservedRatio,
                    remainingScore, balanceScore, stockoutResilience);
            evaluated.add(new Evaluated(candidate, criteria, score, null,
                    riskLevel(remaining, candidate.productQuantity(), criticalThreshold)));
        }
        var eligible = evaluated.stream().filter(Evaluated::eligible).sorted(eligibleOrder).toList();
        var excluded = evaluated.stream()
                .filter(item -> !item.eligible())
                .sorted(Comparator.comparingInt(item -> item.candidate().warehouseId()))
                .toList();
        var results = new ArrayList<CandidateEvaluation>(evaluated.size());
        int rank = 1;
        for (var item : eligible) {
            results.add(toEvaluation(rank++, item));
        }
        for (var item : excluded) {
            results.add(toEvaluation(null, item));
        }
        var selected = eligible.isEmpty() ? null : eligible.getFirst();
        return new AllocationDecision(
                type,
                request.productId(),
                request.quantity(),
                weights,
                selected == null ? null : selected.candidate().warehouseId(),
                selected == null ? null : selected.candidate().warehouseName(),
                selected == null ? null : selected.score(),
                results);
    }

    private static StockoutRiskLevel riskLevel(long remaining, long productQuantity, double criticalThreshold) {
        if (productQuantity <= 0) {
            return StockoutRiskLevel.CRITICAL;
        }
        double remainingRatio = clamp((double) remaining / productQuantity);
        if (remaining <= criticalThreshold * productQuantity) {
            return StockoutRiskLevel.CRITICAL;
        }
        if (remainingRatio <= Math.min(1.0, 2.0 * criticalThreshold)) {
            return StockoutRiskLevel.HIGH;
        }
        if (remainingRatio <= 0.5) {
            return StockoutRiskLevel.MEDIUM;
        }
        return StockoutRiskLevel.LOW;
    }

    private static CandidateEvaluation toEvaluation(Integer rank, Evaluated item) {
        var candidate = item.candidate();
        return new CandidateEvaluation(
                rank,
                candidate.warehouseId(),
                candidate.warehouseName(),
                item.eligible(),
                item.exclusionReason(),
                candidate.availableQuantity(),
                candidate.productQuantity(),
                candidate.productReservedQuantity(),
                candidate.capacityUnits(),
                candidate.freeCapacityUnits(),
                item.criteria(),
                item.eligible() ? item.score() : null,
                item.eligible() ? item.riskLevel() : null);
    }

    private static double clamp(double value) {
        return Math.max(0.0, Math.min(1.0, value));
    }
}
