# Deploying to AWS

Three stages, cheapest first. Region: **us-west-2 (Oregon)**. Keep the $1 zero-spend and $5 monthly budgets on.

## Stage 1: EC2 + Docker + Caddy (HTTPS, bearer token)

**Launch the instance** (Console → EC2 → Launch instance)
- AMI: Amazon Linux 2023. Type: `t3.micro` (or `t4g.micro` for ARM; both are small).
- Key pair: create one, download the `.pem`, and in WSL: `mv ~/Downloads/key.pem ~/.ssh/ && chmod 400 ~/.ssh/key.pem`
  (Windows Downloads is at `/mnt/c/Users/<you>/Downloads`).
- Security group inbound: SSH (22) from **My IP only**; HTTP (80) and HTTPS (443) from anywhere.
- Advanced details → User data: paste `deploy/aws/ec2-user-data.sh`.

**Deploy**
```bash
ssh -i ~/.ssh/key.pem ec2-user@<public-ip>
git clone https://github.com/<you>/triage-assist.git && cd triage-assist   # or scp the zip
export MCP_AUTH_TOKEN=$(openssl rand -hex 32); echo $MCP_AUTH_TOKEN   # save it
export DOMAIN=<public-ip-with-dashes>.sslip.io     # e.g. 34-210-1-2.sslip.io -> free hostname for TLS
docker compose -f deploy/aws/docker-compose.yml up -d --build
docker compose -f deploy/aws/docker-compose.yml logs -f
```

**Test from WSL**
```bash
python host/agent.py --server https://$DOMAIN/mcp --token <token> "List open incidents"
```

**Save money:** stop the instance when you're not using it (EC2 → Instance state → Stop). An Elastic IP
keeps the address stable but is billed while attached to a stopped instance, so skip it for now.

## Stage 2: Real OAuth with Amazon Cognito

Replace the static token with OAuth 2.1, the way enterprise customers connect MCP servers to Okta / Entra ID.

1. Cognito → create a User Pool, an app client, and a domain. Note the issuer
   (`https://cognito-idp.us-west-2.amazonaws.com/<pool-id>`) and JWKS URL (`<issuer>/.well-known/jwks.json`).
2. In the server, implement the SDK's `TokenVerifier` to validate the JWT signature against JWKS
   (`pyjwt[crypto]` with `PyJWKClient`), check `iss`, `exp`, `client_id`/`aud` and scopes.
3. Pass it in: `MCPServer(..., token_verifier=CognitoVerifier(), auth=AuthSettings(issuer_url=..., resource_server_url=...))`.
   The SDK then serves the protected-resource metadata clients use to discover the authorization server.
4. Map Cognito groups to tools (e.g. only `incident-writers` may call `write_incident_report`).

This is the part to talk about in interviews: it is the same OIDC/JWT work you do with customer IdPs.

## Stage 3: ECS Fargate (demo, then tear down)

ECR repo → push the image → ECS cluster (Fargate) → service behind an Application Load Balancer with an ACM
certificate → logs to CloudWatch Logs; token in Secrets Manager. The load balancer is billed hourly, so deploy,
record a demo and screenshots, then delete the service and ALB.

## Optional: Claude via Amazon Bedrock

Enable Anthropic models in Bedrock (Model access), then in `host/agent.py` swap `anthropic.Anthropic()` for
`anthropic.AnthropicBedrock(aws_region="us-west-2")` and use the Bedrock model ID. Everything then runs in
your AWS account, which is how many enterprises consume Claude.
