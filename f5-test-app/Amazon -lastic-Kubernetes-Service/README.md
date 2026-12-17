# F5 EKS Hello World

A small container-ready Node.js website for testing F5 onboarding and routing.
It serves a Hello World page at `/` and a JSON health response at `/health`.

Run locally with Node.js 22 or later:

```sh
npm start
```

The site listens on port `8080` by default. Set `PORT` to use another port.

Build and run the container:

```sh
docker build -t f5-eks-hello-world .
docker run --rm -p 8080:8080 f5-eks-hello-world
```

Run the route checks with:

```sh
npm test
```

## Deploy to EKS

Build and push the image to the `f5-eks-hello-world` ECR repository, then apply
the Kubernetes resources:

```sh
aws ecr get-login-password --region ca-central-1 --profile f5-dev |
  docker login --username AWS --password-stdin 808773667208.dkr.ecr.ca-central-1.amazonaws.com
docker build --platform linux/amd64 -t 808773667208.dkr.ecr.ca-central-1.amazonaws.com/f5-eks-hello-world:485fd80 .
docker push 808773667208.dkr.ecr.ca-central-1.amazonaws.com/f5-eks-hello-world:485fd80
kubectl apply -f k8s.yaml
kubectl rollout status deployment/f5-eks-hello-world
```

The service uses NodePort `30080` for F5 pool members. Allow that port from the
F5 source addresses in the EKS worker security group before routing traffic to
the nodes.