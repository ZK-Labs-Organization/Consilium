package com.award.log.mcp.tools;

import com.award.log.mcp.AbstractCommandExecutor;
import com.award.log.mcp.McpToolResponses;
import com.award.log.mcp.MinPrivilegeExecutor;
import com.award.log.security.OpsPathPolicy;
import com.award.log.util.OsRuntime;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.tool.annotation.Tool;
import org.springframework.ai.tool.annotation.ToolParam;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;

/**
 * 服务状态巡检与受控重启入口：Linux {@code systemctl --failed}/{@code status}；Windows {@code Get-Service}/{@code sc query}。
 */
@Slf4j
@Component
public class SystemdTool extends AbstractCommandExecutor {

    private static final Pattern SERVICE_NAME = Pattern.compile("^[a-zA-Z0-9@._\\-]{1,128}$");
    private static final int MAX_OUTPUT = 80_000;
    private static final Set<String> ACTIVE_STATES = Set.of(
            "active", "inactive", "activating", "deactivating", "failed", "reloading", "maintenance", "refreshing");

    private final ObjectMapper objectMapper;
    private final MinPrivilegeExecutor minPrivilegeExecutor;
    private final ServiceRestartTool serviceRestartTool;
    private final OpsPathPolicy opsPathPolicy;

    @Autowired
    public SystemdTool(
            @Autowired(required = false) ExecutorService mcpToolExecutor,
            ObjectMapper objectMapper,
            MinPrivilegeExecutor minPrivilegeExecutor,
            ServiceRestartTool serviceRestartTool, OpsPathPolicy opsPathPolicy) {
        super(mcpToolExecutor != null ? mcpToolExecutor : Executors.newCachedThreadPool());
        this.objectMapper = objectMapper;
        this.minPrivilegeExecutor = minPrivilegeExecutor;
        this.serviceRestartTool = serviceRestartTool;
        this.opsPathPolicy = opsPathPolicy;
    }

    String evidenceDirectory() {
        return System.getenv("THRESHCORE_SERVICE_EVIDENCE_DIR");
    }

    @Tool(name = "listFailedSystemdUnits",
            description = "列出异常服务：Linux 用 systemctl --failed；Windows 用「应自动启动但未运行」的服务")
    public String listFailedSystemdUnits() throws JsonProcessingException {
        long start = System.currentTimeMillis();
        List<String> cmd;
        if (OsRuntime.isWindows()) {
            // 仅「应自动启动却未运行」或异常状态；排除大量正常的 Disabled/手动停止服务
            String ps = "Get-Service | Where-Object {"
                    + " ($_.Status -eq 'Stopped' -and $_.StartType -eq 'Automatic')"
                    + " -or ($_.Status -in @('StopPending','Paused'))"
                    + " } | Select-Object Name,Status,StartType"
                    + " | Format-Table -AutoSize | Out-String -Width 200";
            cmd = List.of("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps);
        } else {
            cmd = List.of("systemctl", "--failed", "--no-pager", "--no-legend");
        }
        CommandResult r = minPrivilegeExecutor.executeSafely(cmd, 45_000L);
        return wrap(OsRuntime.isWindows() ? "windows-service-anomaly" : "systemd-failed", cmd, r, start, null);
    }

    @Tool(name = "getServiceStatus",
            description = "查询单个服务单元状态（Linux: systemctl status；Windows: sc query），只读")
    public String getServiceStatus(
            @ToolParam(description = "服务单元名，如 nginx、mysql（不含 .service 亦可）", required = true) String serviceName
    ) throws JsonProcessingException {
        long start = System.currentTimeMillis();
        if (serviceName == null || serviceName.isBlank()) {
            return McpToolResponses.error(objectMapper, "服务名不能为空", start);
        }
        String svc = serviceName.trim();
        if (!SERVICE_NAME.matcher(svc).matches()) {
            return McpToolResponses.error(objectMapper, "服务名格式不合法", start);
        }
        String unit = svc.endsWith(".service") ? svc : svc + ".service";

        List<String> cmd;
        if (OsRuntime.isWindows()) {
            cmd = List.of("sc", "query", svc.replace(".service", ""));
        } else if (evidenceDirectory() != null && !evidenceDirectory().isBlank()) {
            // Obtain status and the stderr binding in one bounded, read-only query.
            // A second invocation lookup could time out independently of status.
            cmd = List.of("systemctl", "show", unit,
                    MinPrivilegeExecutor.SYSTEMD_OBSERVATION_PROPERTIES,
                    "--no-pager");
        } else {
            cmd = List.of("systemctl", "status", unit, "--no-pager");
        }
        long commandStart = System.nanoTime();
        CommandResult r = minPrivilegeExecutor.executeSafely(cmd, 30_000L);
        long commandMillis = TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - commandStart);
        return wrap("service-status", cmd, r, start, commandMillis);
    }

    /** MCP HTTP 网关：operation = failed | status | restart */
    public String executeGateway(
            String operation,
            String serviceName,
            Boolean dryRun,
            Boolean confirmRestart
    ) throws JsonProcessingException {
        String op = operation == null || operation.isBlank() ? "failed" : operation.trim().toLowerCase();
        return switch (op) {
            case "failed", "list-failed" -> listFailedSystemdUnits();
            case "status" -> getServiceStatus(serviceName);
            case "restart", "reload" -> serviceRestartTool.restartService(serviceName, dryRun, confirmRestart);
            default -> McpToolResponses.error(objectMapper, "未知 operation: " + operation + "；可选 failed|status|restart",
                    System.currentTimeMillis());
        };
    }

    private String wrap(String tool, List<String> cmd, CommandResult r, long start, Long commandMillis)
            throws JsonProcessingException {
        long processingStart = System.nanoTime();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("tool", tool);
        body.put("command", String.join(" ", cmd));
        boolean scopedShow = "service-status".equals(tool) && !OsRuntime.isWindows()
                && "show".equals(cmd.get(1));
        String invocationProperties = scopedShow ? r.output() : null;
        boolean ok = r.success() || (r.output() != null && !r.output().isBlank());
        String out = r.output();
        if (scopedShow) {
            Map<String, String> properties = new LinkedHashMap<>();
            if (out != null) {
                out.lines().forEach(line -> {
                    int separator = line.indexOf('=');
                    if (separator > 0) properties.put(line.substring(0, separator), line.substring(separator + 1));
                });
            }
            String state = properties.get("ActiveState");
            ok = r.success() && cmd.get(2).equals(properties.get("Id"))
                    && properties.get("LoadState") != null && !"not-found".equals(properties.get("LoadState"))
                    && state != null && ACTIVE_STATES.contains(state);
            out = ok ? cmd.get(2) + "\n Active: " + state + "\n\n" + out : "";
        }
        body.put("success", ok);
        body.put("durationMs", System.currentTimeMillis() - start);
        if (out != null && out.length() > MAX_OUTPUT) {
            out = out.substring(0, MAX_OUTPUT) + "\n...[truncated]";
        }
        body.put("output", out != null ? out : "");
        if ("service-status".equals(tool) && !OsRuntime.isWindows()) {
            var observations = ServicePathEvidence.fromStatus(out, opsPathPolicy::isAllowedLogReadPath);
            String directory = evidenceDirectory();
            if (directory != null && !directory.isBlank() && out != null
                    && ServicePathEvidence.failedHeader(out) && observations.isEmpty()) {
                String unit = cmd.get(2);
                var capture = ScopedUnitStderr.read(directory, unit, invocationProperties,
                        opsPathPolicy::isAllowedLogReadPath);
                String effectiveUser = capture.effectiveUser();
                String stderr = capture.stderr();
                if (!stderr.isBlank()) {
                    String capturedOutput = out + "\n\n" + stderr;
                    body.put("output", capturedOutput.length() > MAX_OUTPUT
                            ? capturedOutput.substring(0, MAX_OUTPUT) + "\n...[truncated]" : capturedOutput);
                    observations = ServicePathEvidence.fromStatus(
                            out.split("\\R\\h*\\R", 2)[0] + "\n\n" + stderr, opsPathPolicy::isAllowedLogReadPath,
                            !effectiveUser.isEmpty());
                    if (!observations.isEmpty()) {
                        body.put("path_evidence_source", "unit_invocation_stderr");
                        if (!effectiveUser.isEmpty()) {
                            body.put("effective_user", effectiveUser);
                        }
                    }
                }
            }
            if (!observations.isEmpty()) {
                body.put("path_evidence", observations);
            }
        }
        if (!r.success() && r.error() != null) {
            body.put("stderr", r.error());
        }
        long duration = System.currentTimeMillis() - start;
        if (commandMillis != null) {
            body.put("commandDurationMs", commandMillis);
            body.put("processingDurationMs", TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - processingStart));
        }
        String dataJson = objectMapper.writeValueAsString(body);
        if (ok) {
            return McpToolResponses.success(objectMapper, dataJson, duration);
        }
        return McpToolResponses.warn(objectMapper, dataJson, duration);
    }
}
