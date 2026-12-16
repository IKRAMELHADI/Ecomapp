package fr.aquasave.inventory.allocation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;

import java.util.List;
import org.junit.jupiter.api.Test;

class AllocationEngineTest {
    private final AllocationEngine engine = new AllocationEngine();

    @Test
    void strategiesReplayWithoutChangingTheSuppliedState() {
        var state = new java.util.ArrayList<>(List.of(
                candidate(2, "Lyon", 200, 50, 20, 5),
                candidate(1, "Paris", 100, 90, 10, 2)));
        var original = List.copyOf(state);
        for (var type : AllocationStrategyType.values()) {
            var requests = List.of(new AllocationRequest(101, 5), new AllocationRequest(101, 16));
            var decisions = requests.stream().map(r -> engine.allocate(r, type, state)).toList();
            assertThat(state).containsExactlyElementsOf(original);
            assertThat(requests.stream().map(r -> new AllocationEngine().allocate(r, type, original)).toList())
                    .isEqualTo(decisions);
            assertThat(decisions.get(1).selectedWarehouseId()).isNull();
        }
    }

    @Test
    void smartStockScoresRanksAndExplainsCandidates() {
        var candidates = List.of(
                candidate(1, "Paris", 100, 90, 10, 2),
                candidate(2, "Lyon", 200, 50, 20, 5),
                candidate(3, "Marseille", 100, 10, 4, 0),
                candidate(4, "Nice", 100, 0, 0, 0));
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.SMARTSTOCK, candidates);

        assertThat(decision.strategy()).isEqualTo(AllocationStrategyType.SMARTSTOCK);
        assertThat(decision.selectedWarehouseId()).isEqualTo(2);
        assertThat(decision.selectedWarehouseName()).isEqualTo("Lyon");
        assertThat(decision.selectedScore().doubleValue()).isCloseTo(0.8090277777777778, within(1e-9));
        assertThat(decision.candidates()).hasSize(4);

        var lyon = decision.candidates().get(0);
        assertThat(lyon.rank()).isEqualTo(1);
        assertThat(lyon.eligible()).isTrue();
        assertThat(lyon.exclusionReason()).isNull();
        assertThat(lyon.availableQuantity()).isEqualTo(15);
        assertThat(lyon.freeCapacityUnits()).isEqualTo(150);
        assertThat(lyon.criteria().availability()).isCloseTo(1.0, within(1e-9));
        assertThat(lyon.criteria().capacityHeadroom()).isCloseTo(0.75, within(1e-9));
        assertThat(lyon.criteria().unreservedRatio()).isCloseTo(0.75, within(1e-9));
        assertThat(lyon.criteria().remainingAfterReservation()).isCloseTo(1.0, within(1e-9));
        assertThat(lyon.criteria().interWarehouseBalance()).isCloseTo(7.0 / 9.0, within(1e-9));
        assertThat(lyon.criteria().stockoutResilience()).isCloseTo(0.375, within(1e-9));
        assertThat(lyon.riskLevel()).isEqualTo(StockoutRiskLevel.MEDIUM);
        assertThat(lyon.score().doubleValue()).isCloseTo(0.8090277777777778, within(1e-9));

        var paris = decision.candidates().get(1);
        assertThat(paris.rank()).isEqualTo(2);
        assertThat(paris.eligible()).isTrue();
        assertThat(paris.criteria().availability()).isCloseTo(8.0 / 15.0, within(1e-9));
        assertThat(paris.criteria().capacityHeadroom()).isCloseTo(0.10, within(1e-9));
        assertThat(paris.criteria().unreservedRatio()).isCloseTo(0.80, within(1e-9));
        assertThat(paris.score().doubleValue()).isCloseTo(0.3 * 8.0 / 15.0 + 0.15 * 0.10
                + 0.15 * 0.80 + 0.15 * 0.30 + 0.10 * (1.0 - Math.abs(8.0 / 27.0 - 1.0 / 3.0))
                + 0.15 * 0.125, within(1e-9));

        var marseille = decision.candidates().get(2);
        assertThat(marseille.rank()).isNull();
        assertThat(marseille.eligible()).isFalse();
        assertThat(marseille.exclusionReason()).isEqualTo(AllocationExclusionReason.INSUFFICIENT_AVAILABLE);
        assertThat(marseille.criteria()).isNull();
        assertThat(marseille.score()).isNull();

        var nice = decision.candidates().get(3);
        assertThat(nice.rank()).isNull();
        assertThat(nice.eligible()).isFalse();
        assertThat(nice.exclusionReason()).isEqualTo(AllocationExclusionReason.NO_AVAILABLE_STOCK);
        assertThat(nice.criteria()).isNull();
        assertThat(nice.score()).isNull();
    }

    @Test
    void firstFitSelectsLowestWarehouseIdRegardlessOfScore() {
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.FIRST_FIT, List.of(
                candidate(2, "Lyon", 500, 0, 50, 0),
                candidate(1, "Paris", 100, 90, 10, 2),
                candidate(3, "Marseille", 100, 10, 4, 0)));

        assertThat(decision.selectedWarehouseId()).isEqualTo(1);
        assertThat(decision.candidates().get(0).warehouseId()).isEqualTo(1);
        assertThat(decision.candidates().get(0).rank()).isEqualTo(1);
        assertThat(decision.candidates().get(1).warehouseId()).isEqualTo(2);
        assertThat(decision.candidates().get(1).rank()).isEqualTo(2);
        assertThat(decision.candidates().get(2).exclusionReason())
                .isEqualTo(AllocationExclusionReason.INSUFFICIENT_AVAILABLE);
    }

    @Test
    void maxAvailableUsesDeterministicTieBreakers() {
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.MAX_AVAILABLE, List.of(
                candidate(4, "Nice", 100, 0, 4, 0),
                candidate(2, "Lyon", 100, 90, 10, 0),
                candidate(3, "Marseille", 80, 60, 10, 0),
                candidate(1, "Paris", 100, 80, 10, 0)));

        assertThat(decision.selectedWarehouseId()).isEqualTo(1);
        assertThat(decision.candidates().stream().filter(CandidateEvaluation::eligible)
                .map(CandidateEvaluation::warehouseId).toList()).containsExactly(1, 3, 2);
        assertThat(decision.candidates().stream().filter(e -> !e.eligible())
                .map(CandidateEvaluation::warehouseId).toList()).containsExactly(4);
    }

    @Test
    void smartStockTieBreaksEqualScoresByAvailabilityFreeCapacityThenId() {
        var equal = List.of(
                candidate(5, "Nice", 100, 0, 10, 0),
                candidate(2, "Lyon", 100, 0, 10, 0));
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.SMARTSTOCK, equal);
        assertThat(decision.selectedWarehouseId()).isEqualTo(2);
        assertThat(decision.candidates().get(0).warehouseId()).isEqualTo(2);
        assertThat(decision.candidates().get(1).warehouseId()).isEqualTo(5);

        var sameScoreDifferentAvailability = engine.allocate(new AllocationRequest(101, 5),
                AllocationStrategyType.SMARTSTOCK, List.of(
                        candidate(1, "Paris", 100, 0, 10, 0),
                        candidate(2, "Lyon", 100, 0, 20, 0)), new ScoringWeights(0, 0, 1));
        assertThat(sameScoreDifferentAvailability.selectedWarehouseId()).isEqualTo(2);
        assertThat(sameScoreDifferentAvailability.candidates().get(0).score().doubleValue())
                .isCloseTo(sameScoreDifferentAvailability.candidates().get(1).score().doubleValue(), within(1e-9));
    }

    @Test
    void customWeightsAreNormalizedAndCanChangeSelection() {
        var candidates = List.of(
                candidate(1, "Paris", 100, 0, 10, 0),
                candidate(2, "Lyon", 100, 0, 30, 10));
        var request = new AllocationRequest(101, 5);

        assertThat(engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates)
                .selectedWarehouseId()).isEqualTo(2);
        assertThat(engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                new ScoringWeights(3, 1, 6)).selectedWarehouseId()).isEqualTo(1);
        assertThat(engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                new ScoringWeights(1, 0, 0)).selectedWarehouseId()).isEqualTo(2);

        var weights = new ScoringWeights(3, 1, 6);
        assertThat(weights.availability()).isCloseTo(0.3, within(1e-9));
        assertThat(weights.capacityHeadroom()).isCloseTo(0.1, within(1e-9));
        assertThat(weights.unreservedRatio()).isCloseTo(0.6, within(1e-9));

        var unreservedOnly = engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                new ScoringWeights(0, 0, 1));
        assertThat(unreservedOnly.selectedWarehouseId()).isEqualTo(1);
        assertThat(unreservedOnly.selectedScore().doubleValue()).isCloseTo(1.0, within(1e-9));
    }

    @Test
    void criticalThresholdChangesRiskAndResilience() {
        var request = new AllocationRequest(101, 5);
        var candidates = List.of(candidate(1, "Paris", 100, 0, 10, 0));

        var normal = engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                ScoringWeights.defaults(), 0.20);
        var strict = engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                ScoringWeights.defaults(), 0.50);

        assertThat(normal.candidates().get(0).riskLevel()).isEqualTo(StockoutRiskLevel.MEDIUM);
        assertThat(normal.candidates().get(0).criteria().stockoutResilience()).isCloseTo(0.375, within(1e-9));
        assertThat(strict.candidates().get(0).riskLevel()).isEqualTo(StockoutRiskLevel.CRITICAL);
        assertThat(strict.candidates().get(0).criteria().stockoutResilience()).isZero();
        assertThat(strict.selectedScore().doubleValue()).isLessThan(normal.selectedScore().doubleValue());
    }

    @Test
    void balanceCriterionFavoursBalancedWarehouseShares() {
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.SMARTSTOCK, List.of(
                candidate(1, "Paris", 100, 0, 100, 0),
                candidate(2, "Lyon", 100, 0, 20, 0),
                candidate(3, "Marseille", 100, 0, 20, 0)));

        var paris = decision.candidates().stream().filter(item -> item.warehouseId() == 1).findFirst().orElseThrow();
        var lyon = decision.candidates().stream().filter(item -> item.warehouseId() == 2).findFirst().orElseThrow();
        assertThat(lyon.criteria().interWarehouseBalance()).isGreaterThan(paris.criteria().interWarehouseBalance());
        assertThat(lyon.criteria().interWarehouseBalance()).isCloseTo(0.8095238095238095, within(1e-9));
    }

    @Test
    void invalidCriticalThresholdIsRejected() {
        var request = new AllocationRequest(101, 1);
        var candidates = List.of(candidate(1, "Paris", 10, 0, 5, 0));
        for (double threshold : new double[]{-0.1, 1.0, Double.NaN}) {
            assertThatThrownBy(() -> engine.allocate(request, AllocationStrategyType.SMARTSTOCK, candidates,
                    ScoringWeights.defaults(), threshold)).isInstanceOf(IllegalArgumentException.class);
            assertThatThrownBy(() -> new SmartStockScoring(ScoringWeights.defaults(), threshold))
                    .isInstanceOf(IllegalArgumentException.class);
        }
    }

    @Test
    void invalidWeightsAreRejected() {
        assertThatThrownBy(() -> new ScoringWeights(-1, 0, 0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ScoringWeights(0, 0, 0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ScoringWeights(Double.NaN, 1, 1)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new ScoringWeights(Double.POSITIVE_INFINITY, 1, 1))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void noEligibleCandidateReturnsNoSelectionWithExclusionReasons() {
        var decision = engine.allocate(new AllocationRequest(101, 10), AllocationStrategyType.SMARTSTOCK, List.of(
                candidate(2, "Lyon", 100, 0, 3, 0),
                candidate(1, "Paris", 100, 0, 0, 0)));

        assertThat(decision.selectedWarehouseId()).isNull();
        assertThat(decision.selectedWarehouseName()).isNull();
        assertThat(decision.selectedScore()).isNull();
        assertThat(decision.candidates()).extracting(CandidateEvaluation::warehouseId).containsExactly(1, 2);
        assertThat(decision.candidates()).extracting(CandidateEvaluation::exclusionReason).containsExactly(
                AllocationExclusionReason.NO_AVAILABLE_STOCK,
                AllocationExclusionReason.INSUFFICIENT_AVAILABLE);
        assertThat(decision.candidates()).allSatisfy(item -> {
            assertThat(item.rank()).isNull();
            assertThat(item.eligible()).isFalse();
            assertThat(item.criteria()).isNull();
            assertThat(item.score()).isNull();
        });
    }

    @Test
    void emptyCandidatesReturnNoSelection() {
        var decision = engine.allocate(new AllocationRequest(101, 1), AllocationStrategyType.SMARTSTOCK, List.of());
        assertThat(decision.selectedWarehouseId()).isNull();
        assertThat(decision.selectedScore()).isNull();
        assertThat(decision.candidates()).isEmpty();
        assertThat(decision.weights()).isEqualTo(ScoringWeights.defaults());
    }

    @Test
    void freeCapacityIsClampedWhenWarehouseStockExceedsCapacity() {
        var decision = engine.allocate(new AllocationRequest(101, 5), AllocationStrategyType.SMARTSTOCK,
                List.of(candidate(1, "Paris", 10, 15, 5, 0)));
        assertThat(decision.selectedWarehouseId()).isEqualTo(1);
        assertThat(decision.candidates().get(0).freeCapacityUnits()).isZero();
        assertThat(decision.candidates().get(0).criteria().capacityHeadroom()).isZero();
    }

    @Test
    void rejectsDuplicateWarehousesAndInvalidInputs() {
        assertThatThrownBy(() -> engine.allocate(new AllocationRequest(101, 1),
                AllocationStrategyType.SMARTSTOCK,
                List.of(candidate(1, "Paris", 10, 0, 5, 0), candidate(1, "Lyon", 10, 0, 5, 0))))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationRequest(0, 1)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationRequest(101, 0)).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationCandidate(0, "Paris", 10, 0, 5, 0))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationCandidate(1, " ", 10, 0, 5, 0))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationCandidate(1, "Paris", 10, 0, 5, 6))
                .isInstanceOf(IllegalArgumentException.class);
    }

    @Test
    void engineRejectsIncompleteOrDuplicateStrategyRegistry() {
        assertThatThrownBy(() -> new AllocationEngine(List.of(new FirstFitStrategy())))
                .isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(() -> new AllocationEngine(List.of(new FirstFitStrategy(), new FirstFitStrategy())))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(new AllocationEngine(List.of(new FirstFitStrategy(), new MaxAvailableStrategy(),
                new SmartStockStrategy())).allocate(new AllocationRequest(101, 1), AllocationStrategyType.FIRST_FIT,
                List.of(candidate(1, "Paris", 10, 0, 5, 0))).strategy()).isEqualTo(AllocationStrategyType.FIRST_FIT);
    }

    private static AllocationCandidate candidate(int id, String name, long capacity, long warehouseStock,
            long productQuantity, long reserved) {
        return new AllocationCandidate(id, name, capacity, warehouseStock, productQuantity, reserved);
    }
}
