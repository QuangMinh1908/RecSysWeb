package com.ecommerce.client;

import com.ecommerce.config.AppProperties;
import com.ecommerce.model.dto.ItemView;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class HttpModelClientTest {

    @Test
    void reportsModelVersionReturnedByModelService() throws Exception {
        ItemView item = rank(200, """
                [{"item_id": 1, "p_click": 0.24, "decision": "PASS", "model_version": "AB5_lightgbm"}]""");
        assertEquals("AB5_lightgbm", item.getModelVersion());
        assertEquals(0.24, item.getPClick());
    }

    @Test
    void leavesModelVersionEmptyWhenFallingBackToHeuristic() throws Exception {
        assertNull(rank(422, "{}").getModelVersion());
    }

    private ItemView rank(int status, String body) throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/predict_batch", exchange -> {
            exchange.getRequestBody().readAllBytes();
            byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(status, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        try (ExecutorService executor = Executors.newVirtualThreadPerTaskExecutor()) {
            AppProperties properties = new AppProperties();
            properties.getModel().setUrl("http://127.0.0.1:" + server.getAddress().getPort());
            ItemView item = ItemView.builder().itemId(1L).modelVersion("stale").build();
            return new HttpModelClient(properties, executor, new FallbackModelClient())
                    .rankItems(1, 0, "sua", List.of(item), Map.of(), "2026-11-18").get(0);
        } finally {
            server.stop(0);
        }
    }
}
