param(
    [ValidateSet('us-west-2', 'us-east-1')]
    [string]$Region = 'us-west-2',
    [string]$Profile,
    [Parameter(Mandatory)][string]$SshCidr,
    [Parameter(Mandatory)][string]$PublicKeyPath
)
$ErrorActionPreference = 'Stop'
$ip = $null
if ($SshCidr -notmatch '^([^/]+)/32$' -or
    ![Net.IPAddress]::TryParse($Matches[1], [ref]$ip) -or
    $ip.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'SshCidr must be your IPv4 address followed by /32.'
}

$aws = Join-Path $PSScriptRoot '..\tools\aws.bat'
if (Get-Command aws -ErrorAction SilentlyContinue) { $aws = 'aws' }
$env:AWS_PAGER = ''
$publicKey = (Resolve-Path -LiteralPath $PublicKeyPath).Path
$bootPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot 'bootstrap-ec2.sh')).Path
$awsFlags = @('--region', $Region, '--output', 'json')
if ($Profile) { $awsFlags += @('--profile', $Profile) }
function Invoke-Aws([string[]]$arguments) {
    $output = & $aws @arguments @awsFlags
    if ($LASTEXITCODE -ne 0) { throw "AWS CLI failed for $($arguments[0]) $($arguments[1]) in $Region." }
    if ($output) {
        $parsed = ($output -join "`n") | ConvertFrom-Json
        foreach ($item in $parsed) {
            if ($null -ne $item) { $item }
        }
    }
}

$null = Invoke-Aws @('sts', 'get-caller-identity')
$instances = @(Invoke-Aws @('ec2','describe-instances','--filters','Name=tag:Project,Values=Slipstream',
    'Name=instance-state-name,Values=pending,running,stopping,stopped','--query','Reservations[].Instances[]'))
if ($instances.Count) {
    $instances | Select-Object InstanceId,InstanceType,PublicIpAddress,@{n='State';e={$_.State.Name}}
    return
}

$vpc = Invoke-Aws @('ec2','describe-vpcs','--filters','Name=is-default,Values=true','--query','Vpcs[0].VpcId')
if (!$vpc) { throw "No default VPC in $Region." }
$subnet = Invoke-Aws @('ec2','describe-subnets','--filters',"Name=vpc-id,Values=$vpc",'Name=default-for-az,Values=true',
    '--query','Subnets[0].SubnetId')
if (!$subnet) { throw "No default subnet in $Region." }
$group = Invoke-Aws @('ec2','describe-security-groups','--filters',"Name=vpc-id,Values=$vpc",
    'Name=group-name,Values=slipstream-ssh','--query','SecurityGroups[0].GroupId')
if (!$group) {
    $group = Invoke-Aws @('ec2','create-security-group','--group-name','slipstream-ssh','--description','Slipstream operator SSH',
        '--vpc-id',$vpc,'--query','GroupId')
}
$ranges = @(Invoke-Aws @('ec2','describe-security-groups','--group-ids',$group,'--query',
    'SecurityGroups[0].IpPermissions[?FromPort==`22` && ToPort==`22`].IpRanges[].CidrIp'))
if ($SshCidr -notin $ranges) {
    $null = Invoke-Aws @('ec2','authorize-security-group-ingress','--group-id',$group,'--protocol','tcp','--port','22','--cidr',$SshCidr)
}
$keyName = 'slipstream-operator'
$keys = @(Invoke-Aws @('ec2','describe-key-pairs','--filters',"Name=key-name,Values=$keyName",'--query','KeyPairs[].KeyName'))
if ($keyName -notin $keys) {
    $null = Invoke-Aws @('ec2','import-key-pair','--key-name',$keyName,'--public-key-material',"fileb://$publicKey")
}
$ami = Invoke-Aws @('ssm','get-parameter','--name','/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64',
    '--query','Parameter.Value')
$rootDevice = Invoke-Aws @('ec2','describe-images','--image-ids',$ami,'--query','Images[0].RootDeviceName')
if (!$rootDevice) { throw "Couldn't identify the root device for $ami." }
$result = Invoke-Aws @('ec2','run-instances','--image-id',$ami,'--instance-type','t3.medium',
    '--key-name',$keyName,'--subnet-id',$subnet,'--security-group-ids',$group,'--associate-public-ip-address',
    '--metadata-options','HttpTokens=required','--user-data',"file://$bootPath",
    '--block-device-mappings',"DeviceName=$rootDevice,Ebs={VolumeSize=24,VolumeType=gp3,Encrypted=true}",
    '--tag-specifications','ResourceType=instance,Tags=[{Key=Name,Value=slipstream},{Key=Project,Value=Slipstream}]',
    '--client-token',"slipstream-ec2-$Region",'--query','Instances[0].InstanceId')
$null = Invoke-Aws @('ec2','wait','instance-running','--instance-ids',$result)
Invoke-Aws @('ec2','describe-instances','--instance-ids',$result,'--query',
    'Reservations[0].Instances[0].{InstanceId:InstanceId,PublicIpAddress:PublicIpAddress,State:State.Name}')
