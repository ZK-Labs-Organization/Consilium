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
import java.nio.file.attribute.PosixFileAttributeView;
import java.nio.file.attribute.PosixFilePermission;
import java.util.Arrays;
import java.util.Set;
import java.util.function.Predicate;
import java.util.regex.Pattern;

/** Optional stderr handoff from a trusted, operator-managed per-invocation collector. */
final class ScopedUnitStderr {

    private static final int MAX_BYTES = 8192;
    private static final Pattern USER = Pattern.compile("[a-z_][a-z0-9_-]{0,31}");
    private static final Capture EMPTY = new Capture("", "");

    private ScopedUnitStderr() {
    }

    record Capture(String stderr, String effectiveUser) {}

    private static boolean operatorOwned(PosixFileAttributeView view) throws IOException {
        if (view == null) {
            return false;
        }
        var attrs = view.readAttributes();
        return "root".equals(attrs.owner().getName())
                && !attrs.permissions().contains(PosixFilePermission.GROUP_WRITE)
                && !attrs.permissions().contains(PosixFilePermission.OTHERS_WRITE);
    }

    static Capture read(String configured, String unit, String properties, Predicate<String> allowed) {
        if (configured == null || configured.isBlank() || properties == null
                || !unit.matches("[A-Za-z0-9][A-Za-z0-9@._-]{0,118}\\.service")) {
            return EMPTY;
        }
        if (properties.lines().noneMatch("ActiveState=failed"::equals)) {
            return EMPTY;
        }
        String invocation = properties.lines().filter(line -> line.matches("InvocationID=[a-f0-9]{32}"))
                .findFirst().map(line -> line.substring("InvocationID=".length())).orElse("");
        if (invocation.isEmpty()) {
            return EMPTY;
        }
        try {
            Path directory = Path.of(configured);
            String basename = unit + "." + invocation;
            Path file = Path.of(basename + ".stderr");
            if (!directory.isAbsolute() || !allowed.test(directory.toString())
                    || !allowed.test(directory.resolve(file).toString()) || !directory.toRealPath().equals(directory)) {
                return EMPTY;
            }
            try (var raw = Files.newDirectoryStream(directory)) {
                if (!(raw instanceof SecureDirectoryStream<Path> stream)) {
                    return EMPTY;
                }
                String stderr = readBounded(stream, file, MAX_BYTES);
                if (stderr.isBlank()) {
                    return EMPTY;
                }
                Path identity = Path.of(basename + ".euser");
                return new Capture(stderr, effectiveUser(directory, stream, file, identity, allowed));
            }
        } catch (IOException | IllegalArgumentException | UnsupportedOperationException | SecurityException ignored) {
            return EMPTY;
        }
    }

    private static String effectiveUser(Path directory, SecureDirectoryStream<Path> stream,
                                        Path stderr, Path identity, Predicate<String> allowed) {
        if (!allowed.test(directory.resolve(identity).toString())) {
            return "";
        }
        try {
            if (!operatorOwned(stream.getFileAttributeView(PosixFileAttributeView.class))
                    || !operatorOwned(stream.getFileAttributeView(stderr, PosixFileAttributeView.class,
                                                                   LinkOption.NOFOLLOW_LINKS))
                    || !operatorOwned(stream.getFileAttributeView(identity, PosixFileAttributeView.class,
                                                                   LinkOption.NOFOLLOW_LINKS))) {
                return "";
            }
            String user = readBounded(stream, identity, 64).strip();
            return USER.matcher(user).matches() && !"root".equals(user) ? user : "";
        } catch (IOException | UnsupportedOperationException | SecurityException ignored) {
            return "";
        }
    }

    private static String readBounded(SecureDirectoryStream<Path> stream, Path file, int limit) throws IOException {
        var view = stream.getFileAttributeView(file, BasicFileAttributeView.class, LinkOption.NOFOLLOW_LINKS);
        if (view == null || !view.readAttributes().isRegularFile()) {
            return "";
        }
        try (var channel = stream.newByteChannel(file, Set.of(StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS))) {
            ByteBuffer buffer = ByteBuffer.allocate(limit + 1);
            while (buffer.hasRemaining() && channel.read(buffer) > 0) {
                // The last byte distinguishes an exact-size record from a truncated one.
            }
            return buffer.position() > limit ? ""
                    : new String(Arrays.copyOf(buffer.array(), buffer.position()), StandardCharsets.UTF_8);
        }
    }
}
