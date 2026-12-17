package fr.aquasave.inventory.allocation;

public record CandidateEvaluation(Integer rank, int warehouseId, String warehouseName, boolean eligible,
                                  AllocationExclusionReason exclusionReason, long availableQuantity,
                                  long productQuantity, long reservedQuantity, long capacityUnits,
                                  long freeCapacityUnits, CriterionScores criteria, Double score,
                                  StockoutRiskLevel riskLevel) {}
