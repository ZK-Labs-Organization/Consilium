package com.award.log.mcp.tools;

import com.award.log.mcp.AbstractCommandExecutor.CommandResult;
import com.award.log.mcp.MinPrivilegeExecutor;
import com.award.log.util.OsRuntime;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.concurrent.Executors;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.*;

class DiskToolReadBudgetTest {
    @Test
    void linuxReadHasItsOwnBoundedBudgetAndDoesNotReplayTimeouts() throws Exception {
        var executor = Executors.newSingleThreadExecutor();
        var min = mock(MinPrivilegeExecutor.class);
        var mapper = new ObjectMapper();
        var command = List.of("df", "-h");
        try (var platform = mockStatic(OsRuntime.class)) {
            platform.when(OsRuntime::isWindows).thenReturn(false);
            var tool = new DiskTool(executor, mapper, min, null);
            when(min.executeSafely(command, 20_000L)).thenReturn(
                    new CommandResult(false, "", "command timeout", -1, true));
            assertFalse(mapper.readTree(tool.checkDiskUsage()).path("success").asBoolean());
            verify(min, times(1)).executeSafely(command, 20_000L);
            verifyNoMoreInteractions(min);

            clearInvocations(min);
            when(min.executeSafely(command, 20_000L)).thenReturn(new CommandResult(
                    true, "Filesystem Size Used Avail Use% Mounted on\n/dev/vda 35G 14G 21G 40% /\n", null, 0, false));
            assertTrue(mapper.readTree(tool.checkDiskUsage()).path("success").asBoolean());
            verify(min, times(1)).executeSafely(command, 20_000L);
        } finally {
            executor.shutdownNow();
        }
    }
}
