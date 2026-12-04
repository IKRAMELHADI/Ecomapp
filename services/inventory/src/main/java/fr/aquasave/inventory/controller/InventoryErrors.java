package fr.aquasave.inventory.controller;

import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import fr.aquasave.inventory.service.InventoryService.CapacityExceeded;
import fr.aquasave.inventory.service.InventoryService.WarehouseNotFound;
import fr.aquasave.inventory.service.InventoryService.StockNotFound;
import fr.aquasave.inventory.service.InventoryService.StockConflict;
import fr.aquasave.inventory.service.ReservationService;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class InventoryErrors {
    @ExceptionHandler(StockNotFound.class)
    public ProblemDetail stockNotFound() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, "Stock inexistant pour ce produit et cet entrepôt.");
    }

    @ExceptionHandler(StockConflict.class)
    public ProblemDetail stockConflict(StockConflict exception) {
        return ProblemDetail.forStatusAndDetail(HttpStatus.CONFLICT, exception.getMessage());
    }
    @ExceptionHandler(ReservationService.NotFound.class)
    public ProblemDetail reservationNotFound() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, "Stock ou réservation introuvable.");
    }

    @ExceptionHandler(ReservationService.Conflict.class)
    public ProblemDetail reservationConflict(ReservationService.Conflict exception) {
        return ProblemDetail.forStatusAndDetail(HttpStatus.CONFLICT, exception.getMessage());
    }
    @ExceptionHandler(DuplicateKeyException.class)
    public ProblemDetail duplicate(DuplicateKeyException exception) {
        return ProblemDetail.forStatusAndDetail(HttpStatus.CONFLICT, "Cet entrepôt ou ce stock existe déjà.");
    }

    @ExceptionHandler(WarehouseNotFound.class)
    public ProblemDetail warehouseNotFound() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.NOT_FOUND, "Entrepôt inexistant.");
    }

    @ExceptionHandler(CapacityExceeded.class)
    public ProblemDetail capacityExceeded() {
        return ProblemDetail.forStatusAndDetail(HttpStatus.CONFLICT, "Capacité de l'entrepôt dépassée.");
    }
    @ExceptionHandler(DataAccessException.class)
    public ProblemDetail databaseUnavailable(DataAccessException exception) {
        return ProblemDetail.forStatusAndDetail(HttpStatus.SERVICE_UNAVAILABLE,
                "Le stock est temporairement indisponible.");
    }
}
