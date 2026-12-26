# One tile server variant under test; rendered by run_bench.py.
apiVersion: apps/v1
kind: Deployment
metadata:
  name: rt-server
spec:
  replicas: 1
  selector:
    matchLabels: { app: rt-server }
  template:
    metadata:
      labels: { app: rt-server, variant: "{variant}" }
    spec:
      automountServiceAccountToken: false
      containers:
        - name: server
          image: {image}
          imagePullPolicy: IfNotPresent
          env:
            - { name: MARTIN_CACHE_MB, value: "{cache_mb}" }
            - { name: RUST_LOG, value: "warn" }
          ports:
            - containerPort: 3000
          readinessProbe:
            httpGet: { path: "{ready_path}", port: 3000 }
            periodSeconds: 2
          resources:
            requests: { cpu: "{cpu_request}", memory: "{mem_request}" }
            limits: { memory: "{mem_limit}" }
          securityContext:
            runAsNonRoot: true
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: {read_only_root}
            capabilities: { drop: ["ALL"] }
          volumeMounts:
            - { name: tmp, mountPath: /tmp }
      volumes:
        - name: tmp
          emptyDir: { sizeLimit: 16Mi }
---
apiVersion: v1
kind: Service
metadata:
  name: rt-server
spec:
  selector: { app: rt-server }
  ports:
    - port: 3000
      targetPort: 3000
