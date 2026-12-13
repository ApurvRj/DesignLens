package com.designlens.samples;

import java.util.List;
import java.util.ArrayList;

public class Order {
    private String orderId;
    private String customerEmail;
    private double amount;
    private String paymentType;

    public Order(String orderId, String customerEmail, double amount, String paymentType) {
        this.orderId = orderId;
        this.customerEmail = customerEmail;
        this.amount = amount;
        this.paymentType = paymentType;
    }

    public double getAmount() {
        return amount;
    }

    public String getPaymentType() {
        return paymentType;
    }
}

public class OrderProcessor {
    private MySqlOrderRepository repository;
    private SmtpEmailSender emailSender;
    private List<Order> processedOrders = new ArrayList<>();

    public OrderProcessor() {
        // DIP violation: directly instantiates concrete low-level dependencies
        this.repository = new MySqlOrderRepository();
        this.emailSender = new SmtpEmailSender();
    }

    public void processOrder(Order order) {
        // OCP violation: branching on concrete paymentType string
        if (order.getPaymentType().equals("CARD")) {
            chargeCard(order);
        } else if (order.getPaymentType().equals("UPI")) {
            chargeUpi(order);
        }
        repository.save(order);
        emailSender.sendConfirmation(order);
        processedOrders.add(order);
    }

    public void chargeCard(Order order) {}
    public void chargeUpi(Order order) {}
    public void generateInvoicePdf(Order order) {}
    public void exportAccountingCsv() {}
}

class MySqlOrderRepository {
    public void save(Order order) {}
}

class SmtpEmailSender {
    public void sendConfirmation(Order order) {}
}
