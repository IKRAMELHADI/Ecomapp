package fr.aquasave.inventory.service;

import fr.aquasave.inventory.allocation.AllocationCandidate;
import fr.aquasave.inventory.allocation.AllocationDecision;
import fr.aquasave.inventory.allocation.AllocationEngine;
import fr.aquasave.inventory.allocation.AllocationRequest;
import fr.aquasave.inventory.allocation.AllocationStrategyType;
import fr.aquasave.inventory.allocation.SmartStockScoring;
import fr.aquasave.inventory.dto.AllocationRecommendationResponse;
import fr.aquasave.inventory.repository.InventoryRepository;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class AllocationService {
    private final InventoryRepository repository;
    private final AllocationEngine engine;
    private final SmartStockScoring scoring;
    private final AllocationStrategyType defaultStrategy;

    public AllocationService(InventoryRepository repository, AllocationEngine engine, SmartStockScoring scoring,
            AllocationStrategyType defaultStrategy) {
        this.repository = repository;
        this.engine = engine;
        this.scoring = scoring;
        this.defaultStrategy = defaultStrategy;
    }

    @Transactional(readOnly = true)
    public AllocationDecision suggest(int productId, int quantity) {
        return suggest(productId, quantity, null);
    }

    @Transactional(readOnly = true)
    public AllocationDecision suggest(int productId, int quantity, AllocationStrategyType strategy) {
        var request = new AllocationRequest(productId, quantity);
        var chosen = strategy == null ? defaultStrategy : strategy;
        return engine.allocate(request, chosen, snapshot(productId), scoring.weights(), scoring.criticalThreshold());
    }

    private List<AllocationCandidate> snapshot(int productId) {
        return repository.allocationCandidates(productId).stream()
                .map(row -> new AllocationCandidate(row.warehouseId(), row.warehouseName(), row.capacityUnits(),
                        row.warehouseStockUnits(), row.productQuantity(), row.productReservedQuantity()))
                .toList();
    }

    public record Comparison(List<AllocationRecommendationResponse> decisions,
                             Map<String, Double> weights, double threshold) {}

    @Transactional(readOnly = true)
    public Comparison compare(int productId, int quantity) {
        var request = new AllocationRequest(productId, quantity);
        var candidates = snapshot(productId);
        var w = scoring.weights();
        var decisions = Arrays.stream(AllocationStrategyType.values())
                .map(type -> engine.allocate(request, type, candidates, w, scoring.criticalThreshold()))
                .map(AllocationRecommendationResponse::from).toList();
        return new Comparison(decisions, Map.of(
                "availability", w.availability(), "capacity_headroom", w.capacityHeadroom(),
                "unreserved_ratio", w.unreservedRatio(), "remaining_after_reservation", w.remainingAfterReservation(),
                "inter_warehouse_balance", w.interWarehouseBalance(), "stockout_resilience", w.stockoutResilience()),
                scoring.criticalThreshold());
    }

    @Transactional(readOnly = true)
    public AllocationRecommendationResponse recommend(int productId, int quantity, AllocationStrategyType strategy) {
        return AllocationRecommendationResponse.from(suggest(productId, quantity, strategy));
    }
}
