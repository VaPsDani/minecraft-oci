FROM fnproject/go:1.23-dev as build-stage
WORKDIR /function
WORKDIR /go/src/func/
ENV GO111MODULE=on
ENV GOPROXY=https://proxy.golang.org,direct
ENV GOSUMDB=sum.golang.org
COPY . .
RUN go get github.com/fnproject/fdk-go@latest
RUN go mod tidy
RUN go build -o func -v
FROM fnproject/go:1.23
WORKDIR /function
COPY --from=build-stage /go/src/func/func /function/
ENTRYPOINT ["./func"]
