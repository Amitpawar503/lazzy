package com.airtel.online.safetyhub.exception.handler;

import com.airtel.online.safetyhub.enums.errorcodes.AppErrorCode;
import com.airtel.online.safetyhub.exception.AdapterException;
import com.airtel.online.safetyhub.exception.AppError;
import com.airtel.online.safetyhub.exception.ServiceException;
import com.airtel.online.safetyhub.pojo.vos.ErrorDetail;
import com.airtel.online.safetyhub.pojo.vos.ErrorResponse;
import com.airtel.online.safetyhub.util.TraceSupport;
import com.airtel.online.safetyhub.util.ValidationUtil;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.support.DefaultMessageSourceResolvable;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.ResponseEntity;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ControllerAdvice;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.context.request.WebRequest;
import org.springframework.web.servlet.mvc.method.annotation.ResponseEntityExceptionHandler;

import java.util.List;

/**
 * Produces the canonical FLAT error envelope and derives the HTTP status + SH-code from the
 * {@link AppError} itself, so FORBIDDEN -> 403, RESOURCE_NOT_FOUND -> 404, RATE_LIMIT -> 429 and a
 * downstream timeout -> 504 are all reachable (previously everything collapsed to 400 or 502).
 */
@Slf4j
@ControllerAdvice(basePackages = "com.airtel.online.safetyhub.controller")
@RequiredArgsConstructor
public class GlobalExceptionHandler extends ResponseEntityExceptionHandler {

    private final TraceSupport traceSupport;

    @Override
    protected ResponseEntity<Object> handleMethodArgumentNotValid(MethodArgumentNotValidException ex,
                                                                  HttpHeaders headers,
                                                                  HttpStatusCode status,
                                                                  WebRequest request) {
        String reason = ex.getBindingResult().getAllErrors().stream()
                .findFirst()
                .map(DefaultMessageSourceResolvable::getDefaultMessage)
                .orElse(AppErrorCode.VALIDATION_FAILED.getMessage());
        String field = ex.getBindingResult().getFieldErrors().stream()
                .findFirst().map(FieldError::getField).orElse(null);
        return ResponseEntity.badRequest().body((Object) body(AppErrorCode.VALIDATION_FAILED, reason, field));
    }

    @Override
    protected ResponseEntity<Object> handleMissingServletRequestParameter(MissingServletRequestParameterException ex,
                                                                          HttpHeaders headers,
                                                                          HttpStatusCode status,
                                                                          WebRequest request) {
        String message = "Query parameter '" + ex.getParameterName() + "' is required";
        log.warn("Missing request parameter name={}", ex.getParameterName());
        return ResponseEntity.badRequest().body((Object) body(AppErrorCode.VALIDATION_FAILED, message, ex.getParameterName()));
    }

    @ExceptionHandler(MissingRequestHeaderException.class)
    public ResponseEntity<ErrorResponse> handleMissingRequestHeader(MissingRequestHeaderException ex) {
        String message = AppErrorCode.HEADER_MANDATORY.getMessage() + ": " + ex.getHeaderName();
        log.warn("Missing request header name={}", ex.getHeaderName());
        return toError(AppErrorCode.HEADER_MANDATORY, message, ex.getHeaderName());
    }

    @ExceptionHandler(ServiceException.class)
    public ResponseEntity<ErrorResponse> handleServiceException(ServiceException ex) {
        AppError error = ex.getAppError() != null ? ex.getAppError() : AppErrorCode.UNKNOWN_ERROR;
        log.warn("Service failure code={} status={} message={}",
                error.getErrorcode(), error.getHttpStatus().value(), ex.getMessage());
        return toError(error, resolveMessage(ex, error), null);
    }

    @ExceptionHandler(AdapterException.class)
    public ResponseEntity<ErrorResponse> handleAdapterException(AdapterException ex) {
        AppError error = ex.getAppError() != null ? ex.getAppError() : AppErrorCode.UNKNOWN_ERROR;
        log.error("Downstream adapter failure code={} status={}",
                error.getErrorcode(), error.getHttpStatus().value(), ex);
        return toError(error, error.getMessage(), null);
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ErrorResponse> handleGenericException(Exception ex) {
        log.error("Unhandled exception message={}", ex.getMessage(), ex);
        return toError(AppErrorCode.UNKNOWN_ERROR, AppErrorCode.UNKNOWN_ERROR.getMessage(), null);
    }

    private ResponseEntity<ErrorResponse> toError(AppError error, String message, String field) {
        return ResponseEntity.status(error.getHttpStatus()).body(body(error, message, field));
    }

    private ErrorResponse body(AppError error, String message, String field) {
        return new ErrorResponse(
                error.getErrorcode(),
                message,
                error.getHttpStatus().value(),
                traceSupport.currentTraceId(),
                List.of(new ErrorDetail(error.getErrorcode(), message, field)));
    }

    /** Prefer a caller-supplied human message; fall back to the error's default when the exception
     *  message is blank or is just the SH code. */
    private String resolveMessage(Exception ex, AppError error) {
        String raw = ex.getMessage();
        return (!ValidationUtil.isBlank(raw) && !raw.equals(error.getErrorcode())) ? raw : error.getMessage();
    }
}
