package com.award.log.mcp.tools;

import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ServicePathEvidenceTest {

    @TempDir
    Path root;

    @Test
    void identifiesObservedComponentsAndSuppressesOutOfScopePaths() throws Exception {
        assumeTrue(Files.getFileStore(root).supportsFileAttributeView("posix"));
        Path base = root.toRealPath();
        Path blocker = Files.writeString(base.resolve("data"), "fixture");
        Path symptom = blocker.resolve("config");
        String output = " Loaded: loaded\n Active: failed (Result: exit-code)\n\n"
                + "worker[123]: cat: " + symptom + ": Not a directory\n"
                + "worker[123]: cat: /outside/secret: No such file or directory";
        List<Map<String, Object>> rows = ServicePathEvidence.fromStatus(output,
                path -> path.equals(base.toString()) || path.startsWith(base + "/"));
        assertEquals(1, rows.size());
        assertEquals(20, rows.get(0).get("errno"));
        assertEquals(symptom.toString(), rows.get(0).get("operation_path"));
        var components = (List<?>) rows.get(0).get("components");
        assertEquals(2, components.size());
        assertEquals(blocker.toString(), ((Map<?, ?>) components.get(1)).get("path"));
        assertTrue(((String) ((Map<?, ?>) components.get(1)).get("mode")).startsWith("-"));
    }

    @Test
    void avoidsTraversalThroughLinksAndIgnoresPreviousErrorsOnAnActiveService() throws Exception {
        assumeTrue(Files.getFileStore(root).supportsFileAttributeView("posix"));
        Path base = root.toRealPath();
        Path link = Files.createSymbolicLink(base.resolve("link"), Path.of("/"));
        String failure = " Active: failed\n\ncat: " + link.resolve("missing") + ": No such file or directory";
        var rows = ServicePathEvidence.fromStatus(failure, path -> path.startsWith(base.toString()));
        assertEquals(List.of(), rows.get(0).get("components"));
        assertTrue(ServicePathEvidence.fromStatus(failure.replace("Active: failed", "Active: active"),
                path -> true).isEmpty());
    }
}
