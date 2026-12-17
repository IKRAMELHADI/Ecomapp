package fr.aquasave.inventory.config;

import fr.aquasave.inventory.allocation.AllocationEngine;
import fr.aquasave.inventory.allocation.AllocationStrategyType;
import fr.aquasave.inventory.allocation.ScoringWeights;
import fr.aquasave.inventory.allocation.SmartStockScoring;
import java.util.Locale;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class SmartStockConfiguration {
    @Bean
    public AllocationEngine allocationEngine() {
        return new AllocationEngine();
    }

    @Bean
    public ScoringWeights smartStockWeights(
            @Value("${inventory.smartstock.weights.availability:0.30}") double availability,
            @Value("${inventory.smartstock.weights.capacity-headroom:0.15}") double capacityHeadroom,
            @Value("${inventory.smartstock.weights.unreserved-ratio:0.15}") double unreservedRatio,
            @Value("${inventory.smartstock.weights.remaining-after-reservation:0.15}") double remainingAfterReservation,
            @Value("${inventory.smartstock.weights.inter-warehouse-balance:0.10}") double interWarehouseBalance,
            @Value("${inventory.smartstock.weights.stockout-resilience:0.15}") double stockoutResilience) {
        return new ScoringWeights(availability, capacityHeadroom, unreservedRatio, remainingAfterReservation,
                interWarehouseBalance, stockoutResilience);
    }

    @Bean
    public SmartStockScoring smartStockScoring(ScoringWeights weights,
            @Value("${inventory.smartstock.critical-threshold:0.20}") double criticalThreshold) {
        return new SmartStockScoring(weights, criticalThreshold);
    }

    @Bean
    public AllocationStrategyType smartStockDefaultStrategy(
            @Value("${inventory.smartstock.default-strategy:SMARTSTOCK}") String strategy) {
        try {
            return AllocationStrategyType.valueOf(strategy.trim().toUpperCase(Locale.ROOT));
        } catch (IllegalArgumentException invalid) {
            throw new IllegalArgumentException("Invalid inventory.smartstock.default-strategy", invalid);
        }
    }
}
