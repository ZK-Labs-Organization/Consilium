package com.award.log.mcp.tools;

import com.award.log.mcp.AbstractCommandExecutor.CommandResult;
import com.award.log.mcp.MinPrivilegeExecutor;
import com.award.log.security.OpsPathPolicy;
import com.award.log.util.OsRuntime;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;
import java.util.concurrent.Executors;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

class SystemdSingleObservationTest {
    private static final String UNIT = "diagnostic.service";
    private static final List<String> QUERY = List.of("systemctl", "show", UNIT,
            "--property=Id,LoadState,ActiveState,SubState,Result,ExecMainCode,ExecMainStatus,InvocationID", "--no-pager");

    @Test
    void failedStateAndStderrBindingUseOneObservation() throws Exception {
        var executor = Executors.newSingleThreadExecutor();
        var min = mock(MinPrivilegeExecutor.class);
        var policy = mock(OpsPathPolicy.class);
        var mapper = new ObjectMapper();
        String properties = "Id=" + UNIT + "\nLoadState=loaded\nActiveState=failed\nInvocationID=" + "1".repeat(32) + "\n";
        when(min.executeSafely(QUERY, 30_000L)).thenReturn(new CommandResult(true, properties, null, 0, false));
        when(policy.isAllowedLogReadPath(anyString())).thenReturn(true);
        try (var platform = mockStatic(OsRuntime.class); var capture = mockStatic(ScopedUnitStderr.class);
             var paths = mockStatic(ServicePathEvidence.class, CALLS_REAL_METHODS)) {
            platform.when(OsRuntime::isWindows).thenReturn(false);
            capture.when(() -> ScopedUnitStderr.read(eq("/capture"), eq(UNIT), eq(properties), any()))
                    .thenReturn(new ScopedUnitStderr.Capture("cat: /fixture/config: No such file or directory\n",
                                                           "consiliume2e"));
            paths.when(() -> ServicePathEvidence.fromStatus(anyString(), any(), eq(true)))
                    .thenReturn(List.of(Map.of("operation_path", "/fixture/config", "errno", 2)));
            var tool = new SystemdTool(executor, mapper, min, null, policy) {
                @Override String evidenceDirectory() { return "/capture"; }
            };
            JsonNode outer = mapper.readTree(tool.getServiceStatus(UNIT));
            JsonNode body = mapper.readTree(outer.path("data").asText());
            assertTrue(outer.path("success").asBoolean());
            assertTrue(body.path("output").asText().contains("Active: failed"));
            assertTrue(body.path("output").asText().contains("cat: /fixture/config: No such file or directory"));
            assertTrue(body.path("command").asText().startsWith("systemctl show "));
            assertEquals("consiliume2e", body.path("effective_user").asText());
            capture.verify(() -> ScopedUnitStderr.read(eq("/capture"), eq(UNIT), eq(properties), any()), times(1));
            verify(min, times(1)).executeSafely(QUERY, 30_000L);
            verifyNoMoreInteractions(min);
        } finally {
            executor.shutdownNow();
        }
    }

    @Test
    void wrongUnitMissingPropertiesAndTimeoutNeverPublishAValidStatus() throws Exception {
        var executor = Executors.newSingleThreadExecutor();
        var min = mock(MinPrivilegeExecutor.class);
        var mapper = new ObjectMapper();
        try (var platform = mockStatic(OsRuntime.class)) {
            platform.when(OsRuntime::isWindows).thenReturn(false);
            var tool = new SystemdTool(executor, mapper, min, null, mock(OpsPathPolicy.class)) {
                @Override String evidenceDirectory() { return "/capture"; }
            };
            for (String properties : List.of("Id=neighbor.service\nLoadState=loaded\nActiveState=failed\n",
                    "Id=" + UNIT + "\nLoadState=loaded\n", "Id=" + UNIT + "\nLoadState=not-found\nActiveState=inactive\n")) {
                when(min.executeSafely(QUERY, 30_000L)).thenReturn(new CommandResult(true, properties, null, 0, false));
                JsonNode body = mapper.readTree(mapper.readTree(tool.getServiceStatus(UNIT)).path("data").asText());
                assertFalse(body.path("success").asBoolean());
                assertFalse(body.path("output").asText().contains("Active:"));
            }
            when(min.executeSafely(QUERY, 30_000L)).thenReturn(new CommandResult(false,
                    "Id=" + UNIT + "\nLoadState=loaded\nActiveState=failed\n", "command timeout", -1, true));
            JsonNode body = mapper.readTree(mapper.readTree(tool.getServiceStatus(UNIT)).path("data").asText());
            assertFalse(body.path("success").asBoolean());
        } finally {
            executor.shutdownNow();
        }
    }
}
