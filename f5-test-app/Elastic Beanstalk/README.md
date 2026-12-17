# Elastic Beanstalk Hello World

A dependency-free Node.js website for AWS Elastic Beanstalk. It listens on the
`PORT` environment variable supplied by the platform and responds to health
checks at `/`.

Run locally with Node.js 22 or later:

```sh
npm start
```

Open http://localhost:3000/. Run `npm test` for the HTTP checks.

For private deployment, select a VPC and subnet with the required AWS service
access. Do not assign a public IP; allow HTTP traffic only from the intended
F5 or other trusted source. Creating an Elastic Beanstalk environment incurs
AWS resource charges.
