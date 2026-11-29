package com.airtel.online.safetyhub.config.security;

import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.pojo.vos.ErrorDetail;
import com.airtel.online.safetyhub.pojo.vos.ErrorResponse;
import com.airtel.online.safetyhub.util.TraceSupport;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.web.AuthenticationEntryPoint;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.util.List;

/**
 * Emits the canonical {@link ErrorResponse} envelope on a 401 so an auth failure looks exactly like
 * every other error ({@code SH-40101}), instead of Spring Security's default empty 401 body.
 */
@Component
@RequiredArgsConstructor
public class RestAuthenticationEntryPoint implements AuthenticationEntryPoint {

    private final TraceSupport traceSupport;
    private final ObjectMapper objectMapper;

    @Override
    public void commence(HttpServletRequest request,
                         HttpServletResponse response,
                         AuthenticationException authException) throws IOException {
        AppErrorCode error = AppErrorCode.AUTH_TOKEN_INVALID;
        ErrorResponse body = new ErrorResponse(
                error.getErrorcode(),
                error.getMessage(),
                error.getHttpStatus().value(),
                traceSupport.currentTraceId(),
                List.of(new ErrorDetail(error.getErrorcode(), error.getMessage(), null)));
        response.setStatus(error.getHttpStatus().value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        objectMapper.writeValue(response.getOutputStream(), body);
    }
}
