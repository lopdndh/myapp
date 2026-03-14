function login() {
    let password = document.getElementById("password").value;

    fetch("/login", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({password: password})
    })
    .then(response => response.json())
    .then(data => {
        if (data.status === "success") {
            document.querySelector(".login-box").style.display = "none";
            document.getElementById("dashboard").style.display = "block";
        } else {
            document.getElementById("message").innerText = "Wrong Password!";
        }
    });
}