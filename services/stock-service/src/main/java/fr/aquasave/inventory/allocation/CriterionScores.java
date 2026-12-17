package fr.aquasave.inventory.allocation;

public record CriterionScores(double availability, double capacityHeadroom, double unreservedRatio,
                              double remainingAfterReservation, double interWarehouseBalance,
                              double stockoutResilience) {}
