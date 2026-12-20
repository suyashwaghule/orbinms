/// Typed failure hierarchy mapping raw network/HTTP/TLS errors to honest operator copy.
sealed class AppFailure implements Exception {
  const AppFailure({
    required this.message,
    this.technicalDetail,
    this.statusCode,
    this.requestId,
  });

  final String message;
  final String? technicalDetail;
  final int? statusCode;
  final String? requestId;

  bool get isRetryable => switch (this) {
        OfflineFailure() || TimeoutFailure() || ServerFailure() => true,
        RateLimitedFailure() => true,
        _ => false,
      };

  @override
  String toString() => technicalDetail != null ? '$message ($technicalDetail)' : message;
}

final class OfflineFailure extends AppFailure {
  const OfflineFailure({
    super.message = 'No internet connection. Showing last saved data when available.',
    super.technicalDetail,
  });
}

final class CaptivePortalFailure extends AppFailure {
  const CaptivePortalFailure({
    super.message = 'Wi-Fi sign-in required. Complete the network login page and retry.',
    super.technicalDetail,
    super.statusCode,
  });
}

final class TimeoutFailure extends AppFailure {
  const TimeoutFailure({
    super.message = 'The server took too long to respond. Check signal strength and retry.',
    super.technicalDetail,
  });
}

final class TlsFailure extends AppFailure {
  const TlsFailure({
    super.message = 'Secure TLS connection failed. Verify server certificate and date/time.',
    super.technicalDetail,
  });
}

final class UnauthorizedFailure extends AppFailure {
  const UnauthorizedFailure({
    super.message = 'Session expired. Activate this device again to continue.',
    this.reauthRequired = false,
    super.technicalDetail,
    super.statusCode = 401,
    super.requestId,
  });

  final bool reauthRequired;
}

final class ForbiddenFailure extends AppFailure {
  const ForbiddenFailure({
    super.message = 'You do not have permission for this action.',
    super.technicalDetail,
    super.statusCode = 403,
    super.requestId,
  });
}

final class NotFoundFailure extends AppFailure {
  const NotFoundFailure({
    super.message = 'The requested item could not be found.',
    super.technicalDetail,
    super.statusCode = 404,
    super.requestId,
  });
}

final class RateLimitedFailure extends AppFailure {
  const RateLimitedFailure({
    super.message = 'Too many requests. Please wait a moment and try again.',
    this.retryAfter,
    super.technicalDetail,
    super.statusCode = 429,
    super.requestId,
  });

  final Duration? retryAfter;
}

final class ValidationFailure extends AppFailure {
  const ValidationFailure({
    required super.message,
    super.technicalDetail,
    super.statusCode = 400,
    super.requestId,
  });
}

final class ServerFailure extends AppFailure {
  const ServerFailure({
    super.message = 'OrbiNMS server is temporarily unavailable. Please retry shortly.',
    super.technicalDetail,
    super.statusCode,
    super.requestId,
  });
}

final class CancelledFailure extends AppFailure {
  const CancelledFailure({
    super.message = 'Request cancelled.',
  });
}

final class UnknownFailure extends AppFailure {
  const UnknownFailure({
    super.message = 'Something went wrong while contacting OrbiNMS.',
    super.technicalDetail,
    super.statusCode,
    super.requestId,
  });
}
