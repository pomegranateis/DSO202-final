# One Dockerfile for every Go service: docker build --build-arg SERVICE=ledger-service .
# Multi-arch without emulation: the compiler always runs on the build machine's own
# platform and cross-compiles for each --platform target (linux/amd64, linux/arm64).
#   docker buildx build --platform linux/amd64,linux/arm64 --build-arg SERVICE=ledger-service .
FROM --platform=$BUILDPLATFORM golang:1.27-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY gen ./gen
COPY pkg ./pkg
COPY services ./services
ARG SERVICE
ARG TARGETOS=linux
ARG TARGETARCH
RUN --mount=type=cache,target=/go/pkg/mod --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -trimpath -ldflags="-s -w" -o /out/app ./services/${SERVICE}

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/app /app
USER nonroot:nonroot
EXPOSE 8080 50051 9090
ENTRYPOINT ["/app"]
