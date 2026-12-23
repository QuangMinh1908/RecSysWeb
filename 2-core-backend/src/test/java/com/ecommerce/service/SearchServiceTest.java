package com.ecommerce.service;

import com.ecommerce.config.AppProperties;
import com.ecommerce.model.dto.SearchRequest;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class SearchServiceTest {

    private final AppProperties properties = new AppProperties();
    private final SearchService service =
            new SearchService(null, null, null, new QuerySessionStore(properties), new PageAssembler(), properties);

    @Test
    void unknownSessionIsNotFound() {
        var error = assertThrows(ResponseStatusException.class, () -> service.getPage("missing", 2));
        assertEquals(HttpStatus.NOT_FOUND, error.getStatusCode());
    }

    @Test
    void invalidDateIsBadRequest() {
        var request = SearchRequest.builder().keywordId("sua").date("2026-99-99").build();
        var error = assertThrows(ResponseStatusException.class, () -> service.search(request));
        assertEquals(HttpStatus.BAD_REQUEST, error.getStatusCode());
    }
}
