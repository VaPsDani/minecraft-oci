FROM fnproject/go:1.23-dev as build-stage
WORKDIR /function
RUN microdnf install -y git ca-certificates && microdnf clean all
WORKDIR /go/src/func/
ENV GO111MODULE=on
COPY . .
RUN go get github.com/fnproject/fdk-go@latest
RUN go mod tidy
RUN go build -o func -v
FROM fnproject/go:1.23
WORKDIR /function
COPY --from=build-stage /go/src/func/func /function/
ENTRYPOINT ["./func"]
