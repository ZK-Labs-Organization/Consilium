package com.award.log.mcp.tools;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.SecureDirectoryStream;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.BasicFileAttributeView;
import java.util.Arrays;
import java.util.Set;
import java.util.function.Predicate;

/** Optional stderr handoff from a trusted, operator-managed per-invocation collector. */
final class ScopedUnitStderr {

    private static final int MAX_BYTES = 8192;

    private ScopedUnitStderr() {
    }

    static String read(String configured, String unit, String properties, Predicate<String> allowed) {
        if (configured == null || configured.isBlank() || properties == null
                || !unit.matches("[A-Za-z0-9][A-Za-z0-9@._-]{0,118}\\.service")) {
            return "";
        }
        if (properties.lines().noneMatch("ActiveState=failed"::equals)) {
            return "";
        }
        String invocation = properties.lines().filter(line -> line.matches("InvocationID=[a-f0-9]{32}"))
                .findFirst().map(line -> line.substring("InvocationID=".length())).orElse("");
        if (invocation.isEmpty()) {
            return "";
        }
        try {
            Path directory = Path.of(configured);
            Path file = Path.of(unit + "." + invocation + ".stderr");
            if (!directory.isAbsolute() || !allowed.test(directory.toString())
                    || !allowed.test(directory.resolve(file).toString()) || !directory.toRealPath().equals(directory)) {
                return "";
            }
            try (var raw = Files.newDirectoryStream(directory)) {
                if (!(raw instanceof SecureDirectoryStream<Path> stream)) {
                    return "";
                }
                var view = stream.getFileAttributeView(file, BasicFileAttributeView.class, LinkOption.NOFOLLOW_LINKS);
                if (view == null || !view.readAttributes().isRegularFile()) {
                    return "";
                }
                try (var channel = stream.newByteChannel(file, Set.of(StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS))) {
                    ByteBuffer buffer = ByteBuffer.allocate(MAX_BYTES + 1);
                    while (buffer.hasRemaining() && channel.read(buffer) > 0) {
                        // The last byte distinguishes an exact-size record from a truncated one.
                    }
                    return buffer.position() > MAX_BYTES ? ""
                            : new String(Arrays.copyOf(buffer.array(), buffer.position()), StandardCharsets.UTF_8);
                }
            }
        } catch (IOException | IllegalArgumentException | UnsupportedOperationException | SecurityException ignored) {
            return "";
        }
    }
}
