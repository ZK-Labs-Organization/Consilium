package com.award.log.mcp.tools;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ScopedUnitStderrTest {

    @TempDir
    Path directory;

    @Test
    void onlyReadsTheFailedInvocationFromAnAllowedRegularFile() throws Exception {
        assumeTrue(Files.getFileStore(directory).supportsFileAttributeView("posix"));
        Path root = directory.toRealPath();
        String unit = "diagnostic.service";
        String current = "00000000000000000000000000000001";
        String stale = "00000000000000000000000000000002";
        String status = "ActiveState=failed\nInvocationID=" + current + "\n";
        Files.writeString(root.resolve(unit + "." + stale + ".stderr"), "old record");
        Path capture = Files.writeString(root.resolve(unit + "." + current + ".stderr"), "observed failure");
        assertEquals(new ScopedUnitStderr.Capture("observed failure", ""),
                ScopedUnitStderr.read(root.toString(), unit, status, path -> Path.of(path).startsWith(root)));
        assertEquals("", ScopedUnitStderr.read(root.toString(), unit, status, path -> false).stderr());
        assertEquals("", ScopedUnitStderr.read(root.toString(), unit,
                status.replace("failed", "active"), path -> true).stderr());
        assertEquals("", ScopedUnitStderr.read(root.toString(), unit,
                status.replace(current, "00000000000000000000000000000003"), path -> true).stderr());

        Files.writeString(capture, "x".repeat(8193));
        assertEquals("", ScopedUnitStderr.read(root.toString(), unit, status, path -> true).stderr());
        Files.delete(capture);
        Files.createSymbolicLink(capture, root.resolve(unit + "." + stale + ".stderr"));
        assertEquals("", ScopedUnitStderr.read(root.toString(), unit, status, path -> true).stderr());
    }
}
